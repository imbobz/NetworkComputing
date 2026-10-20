import asyncio
import contextlib
from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    Request,
    UploadFile,
    WebSocket,
    status,
)
from fastapi.responses import FileResponse

from .config import Settings, get_settings
from .detector import DetectorProtocol, ImageTooLargeError, InvalidImageError
from .metrics import WS_CONNECTIONS, WS_REJECTED
from .schemas import DetectionResult, ErrorMessage, Health, ModelInfo

router = APIRouter(prefix="/api")


def get_detector(request: Request) -> DetectorProtocol:
    return request.app.state.detector


DetectorDep = Annotated[DetectorProtocol, Depends(get_detector)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


@router.get("/health")
async def health() -> Health:
    return Health()


@router.get("/model")
async def model_info(detector: DetectorDep) -> ModelInfo:
    return detector.info


@router.get("/model/file", response_class=FileResponse)
async def model_file(
    detector: DetectorDep, config: SettingsDep, v: Annotated[str | None, Query()] = None
) -> FileResponse:
    """The ONNX model, for on-device inference. `?v=<version>` URLs never change: cache forever."""
    cache = "public, max-age=31536000, immutable" if v == detector.info.version else "no-cache"
    return FileResponse(
        config.model_path,
        media_type="application/octet-stream",
        filename=config.model_path.name,
        headers={"Cache-Control": cache},
    )


@router.post(
    "/detect",
    responses={
        status.HTTP_413_CONTENT_TOO_LARGE: {"description": "File or picture too large"},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"description": "Not a decodable image"},
    },
)
async def detect(image: UploadFile, detector: DetectorDep, config: SettingsDep) -> DetectionResult:
    """Detect objects in a single uploaded image (multipart field `image`)."""
    data = await image.read(config.max_image_bytes + 1)
    if len(data) > config.max_image_bytes:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Image too large.")
    try:
        return await detector.detect(data, "rest")
    except ImageTooLargeError as exc:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, str(exc)) from exc
    except InvalidImageError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc


async def _process(detector: DetectorProtocol, frame: bytes | None) -> str:
    try:
        if frame is None:
            raise InvalidImageError("Frames must be sent as binary messages.")
        return (await detector.detect(frame, "stream")).model_dump_json()
    except InvalidImageError as exc:
        return ErrorMessage(error=str(exc)).model_dump_json()


@router.websocket("/ws")
async def detect_stream(websocket: WebSocket) -> None:
    """Real-time detection.

    The client sends each frame as a binary message (JPEG/WebP/PNG) and receives one JSON
    `DetectionResult` (or `{"error": ...}`) per frame, in order. Up to `STREAM_PIPELINE` frames
    can be in flight, so the client can send the next frame while the previous one is processed.
    Streams are limited (`MAX_STREAMS`, close code 1013) and closed after `STREAM_IDLE_TIMEOUT`.
    """
    app = websocket.app
    config: Settings = app.state.config
    detector: DetectorProtocol = app.state.detector

    if app.state.streams >= config.max_streams:
        WS_REJECTED.inc()
        await websocket.close(code=1013, reason="Server busy, try again later.")
        return

    await websocket.accept()
    app.state.streams += 1
    WS_CONNECTIONS.inc()
    # Results are sent in the order frames arrived; the bounded queue applies backpressure.
    in_flight: asyncio.Queue[asyncio.Task[str]] = asyncio.Queue(maxsize=config.stream_pipeline)

    async def send_results() -> None:
        while True:
            task = await in_flight.get()
            await websocket.send_text(await task)

    sender = asyncio.create_task(send_results())
    try:
        while not sender.done():
            try:
                message = await asyncio.wait_for(
                    websocket.receive(), timeout=config.stream_idle_timeout
                )
            except TimeoutError:
                await websocket.close(code=1000, reason="Idle timeout.")
                break
            if message["type"] == "websocket.disconnect":
                break
            await in_flight.put(asyncio.create_task(_process(detector, message.get("bytes"))))
    finally:
        sender.cancel()
        while not in_flight.empty():
            in_flight.get_nowait().cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await sender
        app.state.streams -= 1
        WS_CONNECTIONS.dec()

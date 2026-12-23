import argparse
import asyncio
import logging
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

import httpx
import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from manager.monitoring import Metrics
from manager.registry import Registry
from manager.scheduler import Scheduler
from shared.images import read_image
from shared.schemas import (
    DetectionResult,
    Heartbeat,
    InferenceResult,
    SchedulerName,
    WorkerRegistration,
)

logger = logging.getLogger(__name__)


@dataclass
class ManagerConfig:
    scheduler: SchedulerName = "resource_aware"
    static_worker: str | None = None
    heartbeat_ttl: float = 6
    failure_cooldown: float = 3
    request_timeout: float = 5
    max_attempts: int = 2


def create_app(
    config: ManagerConfig | None = None, transport: httpx.AsyncBaseTransport | None = None
) -> FastAPI:
    config = config or ManagerConfig()
    if config.scheduler == "static" and not config.static_worker:
        raise ValueError("Static scheduling requires a worker ID")
    registry = Registry(config.heartbeat_ttl, config.failure_cooldown)
    scheduler = Scheduler(registry, config.scheduler, config.static_worker)
    metrics = Metrics()
    active_cameras: set[str] = set()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async with httpx.AsyncClient(transport=transport, trust_env=False) as client:
            app.state.client = client
            yield

    app = FastAPI(title="Collaborative Edge AI — Resource Manager", lifespan=lifespan)
    app.state.registry = registry
    app.state.metrics = metrics
    app.state.scheduler = scheduler

    @app.get("/health")
    async def health():
        return {"status": "ok", "role": "manager", "scheduler": config.scheduler}

    @app.post("/workers/register")
    async def register(registration: WorkerRegistration):
        try:
            registry.register(registration)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"status": "registered", "worker_id": registration.worker_id}

    @app.post("/workers/heartbeat")
    async def heartbeat(payload: Heartbeat):
        try:
            registry.heartbeat(payload)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        return {"status": "ok"}

    @app.get("/workers")
    async def workers():
        return {"workers": registry.snapshot()}

    @app.get("/metrics")
    async def get_metrics():
        return {"scheduler": config.scheduler, **metrics.snapshot()}

    @app.post("/detect", response_model=DetectionResult)
    async def detect(
        image: Annotated[UploadFile, File()],
        camera_id: Annotated[str, Form(min_length=1, max_length=80)] = "camera_01",
        frame_id: Annotated[int, Form(ge=0)] = 0,
        model: Annotated[str | None, Form(max_length=200)] = None,
        deadline_ms: Annotated[int, Form(ge=50, le=60000)] = 5000,
    ):
        started = time.monotonic()
        metrics.counts["received"] += 1
        if camera_id in active_cameras:
            metrics.counts["busy"] += 1
            raise HTTPException(
                429, "A frame from this camera is already in flight", headers={"Retry-After": "1"}
            )
        active_cameras.add(camera_id)
        try:
            data = await read_image(image)
            excluded: set[str] = set()
            deadline = started + deadline_ms / 1000
            for attempt in range(1, config.max_attempts + 1):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    metrics.counts["deadline_exceeded"] += 1
                    raise HTTPException(504, "Frame deadline exceeded")
                node = scheduler.reserve(model, excluded)
                if node is None:
                    if not excluded and scheduler.candidates(model):
                        metrics.counts["busy"] += 1
                        raise HTTPException(
                            429, "All compatible workers are busy", headers={"Retry-After": "1"}
                        )
                    metrics.counts["unavailable"] += 1
                    raise HTTPException(503, "No available compatible worker")
                worker_id = node.registration.worker_id
                excluded.add(worker_id)
                dispatch_started = time.monotonic()
                try:
                    timeout = min(config.request_timeout, remaining)
                    async with asyncio.timeout(timeout):
                        response = await app.state.client.post(
                            f"{str(node.registration.base_url).rstrip('/')}/infer",
                            files={"image": ("frame.jpg", data, "application/octet-stream")},
                            data={"camera_id": camera_id, "frame_id": str(frame_id)},
                            timeout=timeout,
                        )
                    if response.status_code in (413, 415, 422):
                        metrics.counts["invalid_image"] += 1
                        raise HTTPException(response.status_code, "Worker rejected the image")
                    response.raise_for_status()
                    result = InferenceResult.model_validate(response.json())
                    if (
                        result.worker_id != worker_id
                        or result.camera_id != camera_id
                        or result.frame_id != frame_id
                        or result.model != node.registration.model
                        or result.backend != node.registration.backend
                    ):
                        raise ValueError("Worker returned a result for a different task or model")
                    dispatch_ms = (time.monotonic() - dispatch_started) * 1000
                    overhead = max(0, dispatch_ms - result.worker_time_ms)
                    registry.success(node, result.inference_time_ms, overhead, result.task_seq)
                    final = DetectionResult(
                        **result.model_dump(),
                        scheduler=config.scheduler,
                        attempts=attempt,
                        manager_time_ms=(time.monotonic() - started) * 1000,
                        dispatch_time_ms=dispatch_ms,
                        transport_overhead_ms=overhead,
                    )
                    metrics.success(final)
                    return final
                except (httpx.HTTPError, TimeoutError, ValidationError, ValueError) as exc:
                    registry.fail(node)
                    metrics.counts["dispatch_failures"] += 1
                    logger.warning("Worker %s failed: %s", worker_id, type(exc).__name__)
                    if (
                        isinstance(exc, (TimeoutError, httpx.TimeoutException))
                        and remaining <= config.request_timeout
                    ):
                        # Classify by the exhausted budget, not a second clock sample.
                        # Windows timer resolution can wake just before that sample's deadline.
                        metrics.counts["deadline_exceeded"] += 1
                        raise HTTPException(504, "Frame deadline exceeded") from exc
                finally:
                    registry.release(node)
            if time.monotonic() >= deadline:
                metrics.counts["deadline_exceeded"] += 1
                raise HTTPException(504, "Frame deadline exceeded")
            metrics.counts["failed"] += 1
            raise HTTPException(503, "Inference failed after bounded retries")
        finally:
            active_cameras.discard(camera_id)
            await image.close()

    assets = Path(__file__).resolve().parent.parent / "dashboard"
    app.mount("/assets", StaticFiles(directory=assets), name="assets")

    @app.get("/", include_in_schema=False)
    async def dashboard():
        return FileResponse(assets / "index.html")

    return app


def main():
    parser = argparse.ArgumentParser(description="Start the edge resource manager")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument(
        "--scheduler", choices=["round_robin", "resource_aware", "static"], default="resource_aware"
    )
    parser.add_argument("--static-worker")
    parser.add_argument("--heartbeat-ttl", type=float, default=6)
    parser.add_argument("--request-timeout", type=float, default=5)
    parser.add_argument("--max-attempts", type=int, default=2)
    args = parser.parse_args()
    if args.heartbeat_ttl <= 0 or args.request_timeout <= 0 or args.max_attempts < 1:
        parser.error("Timeouts and max-attempts must be positive")
    if args.scheduler == "static" and not args.static_worker:
        parser.error("--static-worker is required with --scheduler static")
    config = ManagerConfig(
        args.scheduler,
        args.static_worker,
        args.heartbeat_ttl,
        request_timeout=args.request_timeout,
        max_attempts=args.max_attempts,
    )
    uvicorn.run(create_app(config), host=args.host, port=args.port)


if __name__ == "__main__":
    main()

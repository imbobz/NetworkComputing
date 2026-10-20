import asyncio
import contextlib
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from .api import router
from .config import Settings, get_settings
from .detector import Detector, DetectorProtocol
from .metrics import HttpMetricsMiddleware


def create_app(
    config: Settings | None = None,
    detector_factory: Callable[[Settings], DetectorProtocol] = Detector,
) -> FastAPI:
    config = config or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # Loading the model is blocking: keep it off the event loop.
        detector = await run_in_threadpool(detector_factory, config)
        app.state.detector = detector
        app.state.streams = 0
        worker = asyncio.create_task(detector.serve())
        yield
        worker.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await worker

    app = FastAPI(
        title="Object detection server",
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    app.state.config = config
    app.dependency_overrides[get_settings] = lambda: config
    app.add_middleware(HttpMetricsMiddleware)
    app.include_router(router)

    # Prometheus endpoint. Outside /api, so the public proxy never exposes it.
    @app.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    return app

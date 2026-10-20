"""Prometheus metrics, scraped from `/metrics` (internal only: not routed by the proxy)."""

import time

from prometheus_client import Counter, Gauge, Histogram
from starlette.types import ASGIApp, Message, Receive, Scope, Send

_FAST = (0.002, 0.005, 0.01, 0.02, 0.035, 0.05, 0.075, 0.1, 0.15, 0.25, 0.5, 1, 2.5)

INFERENCE_SECONDS = Histogram(
    "detector_inference_seconds", "Model run time per batch", buckets=_FAST
)
PREPROCESS_SECONDS = Histogram(
    "detector_preprocess_seconds", "Decode + letterbox time per image", buckets=_FAST
)
QUEUE_WAIT_SECONDS = Histogram(
    "detector_queue_wait_seconds", "Time an image waits before inference", buckets=_FAST
)
BATCH_SIZE = Histogram(
    "detector_batch_size", "Images per model run", buckets=(1, 2, 3, 4, 6, 8, 12, 16, 32)
)
QUEUE_DEPTH = Gauge("detector_queue_depth", "Images waiting for inference")
IMAGES = Counter("detector_images_total", "Images processed", ["source", "outcome"])
OBJECTS = Counter("detector_objects_total", "Objects detected", ["label"])

WS_CONNECTIONS = Gauge("ws_connections", "Open WebSocket streams")
WS_REJECTED = Counter("ws_rejected_total", "Streams refused because the server was full")

HTTP_REQUESTS = Counter("http_requests_total", "HTTP requests", ["method", "route", "status"])
HTTP_SECONDS = Histogram(
    "http_request_duration_seconds", "HTTP request duration", ["method", "route"], buckets=_FAST
)


class HttpMetricsMiddleware:
    """Pure ASGI middleware (does not buffer bodies, leaves WebSockets alone)."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        start = time.perf_counter()
        status = 500

        async def send_wrapper(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            route = getattr(scope.get("route"), "path", "unmatched")
            if route != "/metrics":
                method = scope["method"]
                HTTP_REQUESTS.labels(method, route, str(status)).inc()
                HTTP_SECONDS.labels(method, route).observe(time.perf_counter() - start)

import asyncio
import re

import httpx
import pytest

from manager.main import ManagerConfig, create_app
from tests.conftest import registration


def worker_result(request, worker_id=None):
    data = request.content.decode("latin-1")
    camera = re.search(r'name="camera_id"\r\n\r\n([^\r]+)', data)[1]
    frame = re.search(r'name="frame_id"\r\n\r\n([^\r]+)', data)[1]
    return {
        "camera_id": camera,
        "frame_id": int(frame),
        "worker_id": worker_id or request.url.host,
        "model": "simulated",
        "backend": "simulated",
        "image_width": 160,
        "image_height": 120,
        "detections": [],
        "inference_time_ms": 10,
        "worker_time_ms": 12,
    }


async def test_failed_worker_retries_another_and_releases_capacity(jpeg):
    calls = []

    async def dispatch(request):
        calls.append(request.url.host)
        if request.url.host == "a":
            raise httpx.ConnectError("Worker disappeared", request=request)
        return httpx.Response(200, json=worker_result(request))

    app = create_app(ManagerConfig(scheduler="round_robin"), httpx.MockTransport(dispatch))
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as c:
            for worker_id in ("a", "b"):
                result = await c.post(
                    "/workers/register", json=registration(worker_id).model_dump(mode="json")
                )
                assert result.status_code == 200
            response = await c.post(
                "/detect",
                files={"image": ("frame.jpg", jpeg)},
                data={"camera_id": "cam", "frame_id": "7"},
            )
            assert response.status_code == 200
            assert response.json()["attempts"] == 2
            assert response.json()["worker_id"] == "b"
            assert calls == ["a", "b"]
            assert all(n.reserved == 0 for n in app.state.registry.nodes.values())
            assert (await c.get("/metrics")).json()["counts"]["successful_failovers"] == 1


async def test_concurrent_requests_cannot_overbook_worker_or_camera(jpeg):
    entered = asyncio.Event()
    release = asyncio.Event()

    async def dispatch(request):
        entered.set()
        await release.wait()
        return httpx.Response(200, json=worker_result(request))

    app = create_app(transport=httpx.MockTransport(dispatch))
    app.state.registry.register(registration())
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as c:
            first = asyncio.create_task(
                c.post("/detect", files={"image": jpeg}, data={"camera_id": "cam1"})
            )
            await asyncio.wait_for(entered.wait(), timeout=2)
            try:
                for camera_id in ("cam1", "cam2"):
                    busy = await c.post(
                        "/detect", files={"image": jpeg}, data={"camera_id": camera_id}
                    )
                    assert busy.status_code == 429
                assert app.state.registry.nodes["a"].reserved == 1
            finally:
                release.set()
            assert (await first).status_code == 200
            assert app.state.registry.nodes["a"].reserved == 0


async def test_deadline_bounds_retries(jpeg):
    async def dispatch(request):
        await asyncio.sleep(0.1)
        return httpx.Response(200, json=worker_result(request))

    app = create_app(transport=httpx.MockTransport(dispatch))
    app.state.registry.register(registration())
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as c:
            response = await c.post("/detect", files={"image": jpeg}, data={"deadline_ms": "50"})
            assert response.status_code == 504
            assert app.state.registry.nodes["a"].reserved == 0


@pytest.mark.parametrize("failure", ["wrong_frame", "malformed", "server_error"])
async def test_invalid_upstream_response_is_not_reported_as_success(jpeg, failure):
    async def dispatch(request):
        if failure == "malformed":
            return httpx.Response(200, json={"unexpected": True})
        if failure == "server_error":
            return httpx.Response(500)
        result = worker_result(request)
        result["frame_id"] += 1
        return httpx.Response(200, json=result)

    app = create_app(ManagerConfig(max_attempts=1), httpx.MockTransport(dispatch))
    app.state.registry.register(registration())
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as c:
            response = await c.post("/detect", files={"image": jpeg})
            assert response.status_code == 503
            assert app.state.registry.nodes["a"].reserved == 0


async def test_no_compatible_worker_and_oversized_image(jpeg):
    app = create_app()
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as c:
            assert (await c.post("/detect", files={"image": jpeg})).status_code == 503
            response = await c.post("/detect", files={"image": b"x" * (5 * 1024 * 1024 + 1)})
            assert response.status_code == 413
            assert (await c.post("/detect", files={"image": jpeg})).status_code == 503


async def test_static_worker_unavailable_is_distinct_from_busy(jpeg):
    app = create_app(ManagerConfig(scheduler="static", static_worker="a"))
    app.state.registry.register(registration("b"))
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as client:
            unavailable = await client.post("/detect", files={"image": jpeg})
            assert unavailable.status_code == 503
            node = app.state.registry.register(registration("a"))
            node.reserved = 1
            busy = await client.post("/detect", files={"image": jpeg})
            assert busy.status_code == 429

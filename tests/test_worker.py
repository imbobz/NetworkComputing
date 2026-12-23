import asyncio

import httpx

from worker.main import WorkerConfig, create_app


async def test_real_worker_api_decodes_image_and_rejects_invalid_data(jpeg):
    app = create_app(
        WorkerConfig(backend="simulated", simulated_delay_ms=10, manager_url="http://127.0.0.1:1")
    )
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://worker"
        ) as c:
            response = await c.post(
                "/infer", files={"image": jpeg}, data={"camera_id": "cam", "frame_id": "9"}
            )
            assert response.status_code == 200
            result = response.json()
            assert result["frame_id"] == 9
            assert result["image_width"] == 160
            assert result["detections"][0]["bbox"] == [40, 30, 120, 90]
            assert result["backend"] == "simulated"
            assert result["worker_time_ms"] >= result["inference_time_ms"]
            invalid = await c.post("/infer", files={"image": b"not an image"})
            assert invalid.status_code == 422
            assert not app.state.worker.active


async def test_cancelled_request_holds_slot_until_cpu_work_finishes(jpeg):
    app = create_app(
        WorkerConfig(backend="simulated", simulated_delay_ms=150, manager_url="http://127.0.0.1:1")
    )
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://worker"
        ) as c:
            first = asyncio.create_task(c.post("/infer", files={"image": jpeg}))
            await asyncio.sleep(0.03)
            assert app.state.worker.active
            first.cancel()
            try:
                await first
            except asyncio.CancelledError:
                pass
            assert app.state.worker.active
            busy = await c.post("/infer", files={"image": jpeg})
            assert busy.status_code == 429
            await asyncio.sleep(0.2)
            assert not app.state.worker.active
            assert (await c.post("/infer", files={"image": jpeg})).status_code == 200

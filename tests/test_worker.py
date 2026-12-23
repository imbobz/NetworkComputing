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
            assert result["task_seq"] == 1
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


async def test_registration_uses_calibrated_estimate_unless_overridden(monkeypatch):
    registrations = []

    async def capture(manager_url, registration, *args):
        registrations.append(registration)

    monkeypatch.setattr("worker.main.heartbeat_loop", capture)
    for override, expected in ((None, 40), (250, 250)):
        app = create_app(
            WorkerConfig(
                backend="simulated",
                simulated_delay_ms=40,
                initial_inference_ms=override,
                manager_url="http://127.0.0.1:1",
            )
        )
        async with app.router.lifespan_context(app):
            await asyncio.sleep(0)
        assert registrations[-1].initial_inference_ms == expected


def test_yolo_engine_calibrates_on_the_median_of_warm_predictions(monkeypatch):
    import sys
    import types

    from worker import inference

    durations = iter([0.5, 0.010, 0.030, 0.020, 0.900, 0.015])  # warm-up, then 5 timed runs

    class FakeResult:
        boxes = None

    class FakeYolo:
        def __init__(self, model):
            pass

        def predict(self, *args, **kwargs):
            clock.now += next(durations)
            return [FakeResult()]

    clock = types.SimpleNamespace(now=0.0)
    monkeypatch.setitem(sys.modules, "ultralytics", types.SimpleNamespace(YOLO=FakeYolo))
    monkeypatch.setattr(inference.time, "monotonic", lambda: clock.now)
    engine = inference.YoloEngine("fake.pt", "cpu", 0.25, 32)
    assert round(engine.calibrated_ms, 6) == 20  # median of 10, 30, 20, 900, 15 ms

import argparse
import asyncio
import logging
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from typing import Annotated, Literal

import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, UploadFile

from shared.images import decode_image, read_image
from shared.schemas import InferenceResult, WorkerRegistration
from worker.heartbeat import ResourceMonitor, heartbeat_loop
from worker.inference import SimulatedEngine, YoloEngine


@dataclass
class WorkerConfig:
    worker_id: str = "worker_01"
    manager_url: str = "http://127.0.0.1:8000"
    advertise_url: str = "http://127.0.0.1:8001"
    backend: Literal["yolo", "simulated"] = "yolo"
    model: str = "yolo11n.pt"
    device: str = "cpu"
    simulated_delay_ms: float = 100
    heartbeat_interval: float = 2
    confidence: float = 0.25
    image_size: int = 640
    # None: use the engine's measured warm-up time (simulated: its configured delay).
    initial_inference_ms: float | None = None


@dataclass
class WorkerState:
    active: bool = False
    # Sequence number of the latest task started in this worker session.
    task_seq: int = 0
    inference_ewma_ms: float | None = None


def create_app(config: WorkerConfig | None = None) -> FastAPI:
    config = config or WorkerConfig()
    state = WorkerState()
    model_name = "simulated" if config.backend == "simulated" else config.model

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="inference")
        loop = asyncio.get_running_loop()
        monitor = ResourceMonitor(config.device)
        task = None
        try:
            app.state.engine = await loop.run_in_executor(
                executor,
                lambda: (
                    SimulatedEngine(config.simulated_delay_ms)
                    if config.backend == "simulated"
                    else YoloEngine(
                        config.model, config.device, config.confidence, config.image_size
                    )
                ),
            )
            app.state.executor = executor
            registration = WorkerRegistration(
                worker_id=config.worker_id,
                session_id=str(uuid.uuid4()),
                base_url=config.advertise_url,
                model=model_name,
                backend=config.backend,
                device=config.device,
                initial_inference_ms=config.initial_inference_ms or app.state.engine.calibrated_ms,
            )
            task = asyncio.create_task(
                heartbeat_loop(
                    config.manager_url.rstrip("/"),
                    registration,
                    state,
                    config.heartbeat_interval,
                    monitor,
                )
            )
            yield
        finally:
            if task:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
            monitor.close()
            executor.shutdown(wait=False, cancel_futures=True)

    app = FastAPI(title=f"Edge Compute Worker — {config.worker_id}", lifespan=lifespan)
    app.state.worker = state

    @app.get("/health")
    async def health():
        return {
            "status": "ok",
            "worker_id": config.worker_id,
            "backend": config.backend,
            "model": model_name,
            "active_tasks": int(state.active),
        }

    def run_inference(data: bytes, camera_id: str, frame_id: int, started: float, seq: int):
        image = decode_image(data)
        inference_started = time.monotonic()
        detections = app.state.engine.predict(image)
        inference_ms = (time.monotonic() - inference_started) * 1000
        return InferenceResult(
            camera_id=camera_id,
            frame_id=frame_id,
            worker_id=config.worker_id,
            model=model_name,
            backend=config.backend,
            image_width=image.width,
            image_height=image.height,
            detections=detections,
            inference_time_ms=inference_ms,
            worker_time_ms=(time.monotonic() - started) * 1000,
            task_seq=seq,
        )

    @app.post("/infer", response_model=InferenceResult)
    async def infer(
        image: Annotated[UploadFile, File()],
        camera_id: Annotated[str, Form(min_length=1, max_length=80)] = "camera_01",
        frame_id: Annotated[int, Form(ge=0)] = 0,
    ):
        if state.active:
            raise HTTPException(429, "Worker is busy", headers={"Retry-After": "1"})
        state.active = True
        state.task_seq += 1
        seq = state.task_seq
        started = time.monotonic()
        future = None
        try:
            data = await read_image(image)
            future = asyncio.get_running_loop().run_in_executor(
                app.state.executor, run_inference, data, camera_id, frame_id, started, seq
            )

            def finished(completed):
                state.active = False
                if not completed.cancelled() and completed.exception() is None:
                    elapsed = completed.result().inference_time_ms
                    state.inference_ewma_ms = (
                        elapsed
                        if state.inference_ewma_ms is None
                        else (0.25 * elapsed + 0.75 * state.inference_ewma_ms)
                    )

            future.add_done_callback(finished)
            # A timed-out HTTP client cannot cancel an already running GPU/CPU call.
            # Keep capacity reserved until the executor actually finishes.
            return await asyncio.shield(future)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        finally:
            if future is None:
                state.active = False
            await image.close()

    return app


def main():
    parser = argparse.ArgumentParser(description="Start a single-model compute worker")
    parser.add_argument("--worker-id", default="worker_01")
    parser.add_argument("--manager", default="http://127.0.0.1:8000")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8001)
    parser.add_argument("--advertise-url", help="Worker URL reachable from the manager")
    parser.add_argument("--backend", choices=["yolo", "simulated"], default="yolo")
    parser.add_argument("--model", default="yolo11n.pt")
    parser.add_argument("--device", default="cpu", help="cpu, 0, or cuda:0")
    parser.add_argument("--simulated-delay-ms", type=float, default=100)
    parser.add_argument("--heartbeat-interval", type=float, default=2)
    parser.add_argument("--confidence", type=float, default=0.25)
    parser.add_argument("--image-size", type=int, default=640)
    parser.add_argument(
        "--initial-inference-ms",
        type=float,
        help="Override the initial cost estimate (default: measured during warm-up)",
    )
    args = parser.parse_args()
    if (
        args.simulated_delay_ms <= 0
        or args.heartbeat_interval <= 0
        or (args.initial_inference_ms is not None and args.initial_inference_ms <= 0)
        or args.image_size <= 0
        or not 0 <= args.confidence <= 1
    ):
        parser.error("Timing/image-size values must be positive; confidence must be in [0, 1]")
    if args.host == "0.0.0.0" and not args.advertise_url:
        parser.error("Set --advertise-url to this worker's LAN address")
    config = WorkerConfig(
        worker_id=args.worker_id,
        manager_url=args.manager,
        advertise_url=args.advertise_url or f"http://127.0.0.1:{args.port}",
        backend=args.backend,
        model=args.model,
        device=args.device,
        simulated_delay_ms=args.simulated_delay_ms,
        heartbeat_interval=args.heartbeat_interval,
        confidence=args.confidence,
        image_size=args.image_size,
        initial_inference_ms=args.initial_inference_ms,
    )
    logging.basicConfig(level=logging.INFO)
    uvicorn.run(create_app(config), host=args.host, port=args.port)


if __name__ == "__main__":
    main()

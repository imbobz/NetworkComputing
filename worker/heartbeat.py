import asyncio
import logging

import httpx
import psutil

from shared.schemas import Heartbeat, WorkerRegistration

logger = logging.getLogger(__name__)


class ResourceMonitor:
    def __init__(self, device: str):
        self.nvml = None
        self.handle = None
        psutil.cpu_percent(interval=None)
        if device != "cpu":
            try:
                import pynvml

                pynvml.nvmlInit()
                self.nvml = pynvml
                index = int(device.removeprefix("cuda:"))
                self.handle = pynvml.nvmlDeviceGetHandleByIndex(index)
            except Exception as exc:
                # NVML is optional; CUDA inference does not depend on it.
                logger.info("GPU telemetry unavailable: %s", type(exc).__name__)

    def sample(self) -> dict:
        gpu = memory = None
        if self.nvml is not None and self.handle is not None:
            try:
                gpu = float(self.nvml.nvmlDeviceGetUtilizationRates(self.handle).gpu)
                info = self.nvml.nvmlDeviceGetMemoryInfo(self.handle)
                memory = info.used / info.total * 100
            except self.nvml.NVMLError:
                pass
        return {
            "cpu_percent": psutil.cpu_percent(interval=None),
            "memory_percent": psutil.virtual_memory().percent,
            "gpu_percent": gpu,
            "gpu_memory_percent": memory,
        }

    def close(self):
        if self.nvml is not None:
            self.nvml.nvmlShutdown()


async def heartbeat_loop(
    manager_url: str,
    registration: WorkerRegistration,
    state,
    interval: float,
    monitor: ResourceMonitor,
):
    registered = False
    async with httpx.AsyncClient(timeout=2, trust_env=False) as client:
        while True:
            try:
                if not registered:
                    response = await client.post(
                        f"{manager_url}/workers/register", json=registration.model_dump(mode="json")
                    )
                    response.raise_for_status()
                    registered = True
                    logger.info("Registered worker %s", registration.worker_id)
                payload = Heartbeat(
                    worker_id=registration.worker_id,
                    session_id=registration.session_id,
                    active_tasks=int(state.active),
                    active_task_seq=state.task_seq if state.active else None,
                    inference_ewma_ms=state.inference_ewma_ms,
                    **monitor.sample(),
                )
                response = await client.post(
                    f"{manager_url}/workers/heartbeat", json=payload.model_dump()
                )
                if response.status_code == 404:
                    registered = False
                else:
                    response.raise_for_status()
            except httpx.HTTPError as exc:
                registered = False
                logger.warning("Manager unreachable; will retry: %s", type(exc).__name__)
            await asyncio.sleep(interval)

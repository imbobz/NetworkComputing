import asyncio
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

from .metrics import BATCH_SIZE, INFERENCE_SECONDS, QUEUE_DEPTH, QUEUE_WAIT_SECONDS


@dataclass(slots=True)
class _Job:
    tensor: np.ndarray
    future: asyncio.Future[np.ndarray]
    queued_at: float = field(default_factory=time.perf_counter)


class Batcher:
    """Groups images waiting for the model into batches (dynamic batching).

    When several streams send frames at the same time, one model run serves them all: a batch of 4
    costs far less than 4 separate runs (≈40% less on CPU, much more on GPU). With a single client
    nothing waits: a lone image runs as soon as the previous batch is done (plus `max_wait`).
    Only tensors of the same shape can be stacked, so a batch takes the oldest job and the next
    ones with its shape; the others go in a following batch.
    """

    def __init__(
        self, run: Callable[[np.ndarray], np.ndarray], *, max_batch: int, max_wait: float
    ) -> None:
        self._run = run
        self._max_batch = max_batch
        self._max_wait = max_wait
        self._pending: deque[_Job] = deque()
        self._wakeup = asyncio.Event()

    async def submit(self, tensor: np.ndarray) -> np.ndarray:
        future = asyncio.get_running_loop().create_future()
        self._pending.append(_Job(tensor, future))
        QUEUE_DEPTH.set(len(self._pending))
        self._wakeup.set()
        return await future

    def _take_batch(self) -> list[_Job]:
        shape = self._pending[0].tensor.shape
        batch: list[_Job] = []
        rest: deque[_Job] = deque()
        while self._pending:
            job = self._pending.popleft()
            if job.future.done():  # caller gone (client disconnected)
                continue
            if len(batch) < self._max_batch and job.tensor.shape == shape:
                batch.append(job)
            else:
                rest.append(job)
        self._pending = rest
        QUEUE_DEPTH.set(len(rest))
        return batch

    async def run_forever(self) -> None:
        while True:
            if not self._pending:
                self._wakeup.clear()
                await self._wakeup.wait()
            if self._max_wait and len(self._pending) < self._max_batch:
                await asyncio.sleep(self._max_wait)  # let concurrent frames join the batch

            batch = self._take_batch()
            if not batch:
                continue
            now = time.perf_counter()
            for job in batch:
                QUEUE_WAIT_SECONDS.observe(now - job.queued_at)
            BATCH_SIZE.observe(len(batch))

            try:
                with INFERENCE_SECONDS.time():
                    outputs = await asyncio.to_thread(
                        self._run, np.stack([job.tensor for job in batch])
                    )
            except Exception as exc:
                for job in batch:
                    if not job.future.done():
                        job.future.set_exception(exc)
                continue
            for job, output in zip(batch, outputs, strict=True):
                if not job.future.done():
                    job.future.set_result(output)

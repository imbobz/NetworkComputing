import asyncio

import numpy as np
import pytest

from application.batcher import Batcher


class Model:
    def __init__(self) -> None:
        self.batches: list[int] = []

    def __call__(self, batch: np.ndarray) -> np.ndarray:
        self.batches.append(len(batch))
        return batch * 2


async def _run(batcher: Batcher, *tensors: np.ndarray) -> list[np.ndarray]:
    worker = asyncio.create_task(batcher.run_forever())
    try:
        return await asyncio.gather(*(batcher.submit(t) for t in tensors))
    finally:
        worker.cancel()


def test_concurrent_requests_share_a_batch() -> None:
    model = Model()
    batcher = Batcher(model, max_batch=8, max_wait=0.01)
    results = asyncio.run(_run(batcher, *(np.full((3, 4, 4), i, np.float32) for i in range(5))))
    assert model.batches == [5]
    assert [float(r[0, 0, 0]) for r in results] == [0, 2, 4, 6, 8]


def test_batches_are_capped_and_split_by_shape() -> None:
    model = Model()
    batcher = Batcher(model, max_batch=2, max_wait=0.01)
    small, big = np.zeros((3, 4, 4), np.float32), np.zeros((3, 8, 4), np.float32)
    asyncio.run(_run(batcher, small, big, small, small))
    assert sorted(model.batches) == [1, 1, 2]


def test_errors_reach_every_caller() -> None:
    def broken(batch: np.ndarray) -> np.ndarray:
        raise RuntimeError("boom")

    batcher = Batcher(broken, max_batch=4, max_wait=0)
    with pytest.raises(RuntimeError, match="boom"):
        asyncio.run(_run(batcher, np.zeros((3, 4, 4), np.float32)))

"""End-to-end check with the real exported model (skip with `pytest -m "not model"`)."""

import asyncio
from pathlib import Path

import pytest

from application.config import Settings

MODELS_DIR = Path(__file__).parent.parent / "models"
ASSETS = Path(__file__).parent / "assets"

pytestmark = [
    pytest.mark.model,
    pytest.mark.skipif(
        not (MODELS_DIR / "yolo26n.onnx").exists(),
        reason="run `uv run --group export export-model` first",
    ),
]


def test_detects_bus_and_people() -> None:
    from application.detector import Detector

    async def run():
        detector = Detector(Settings(models_dir=MODELS_DIR, device="cpu"))
        worker = asyncio.create_task(detector.serve())
        try:
            return detector, await detector.detect((ASSETS / "bus.jpg").read_bytes())
        finally:
            worker.cancel()

    detector, result = asyncio.run(run())
    labels = [d.label for d in result.detections]
    assert "bus" in labels
    assert labels.count("person") >= 3
    assert (result.width, result.height) == (810, 1080)
    assert detector.info.labels[0] == "person"
    for d in result.detections:
        assert 0 <= d.box.x1 < d.box.x2 <= 1
        assert 0 <= d.box.y1 < d.box.y2 <= 1

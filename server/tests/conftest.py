import asyncio
import io
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from application.app import create_app
from application.config import Settings
from application.imaging import decode
from application.schemas import Box, Detection, DetectionResult, ModelInfo


class FakeDetector:
    """Same contract as `Detector` (real, safe decoding) without a model."""

    def __init__(self, config: Settings) -> None:
        self.config = config
        self.info = ModelInfo(
            name="fake",
            device="cpu",
            labels=["cat"],
            input_size=640,
            version="abc123",
            size_bytes=4,
            url="/api/model/file?v=abc123",
        )

    async def serve(self) -> None:
        await asyncio.Event().wait()

    async def detect(self, data: bytes, source: str = "rest") -> DetectionResult:
        decoded = decode(data, max_pixels=self.config.max_image_pixels, target=640)
        box = Box(x1=0.1, y1=0.2, x2=0.5, y2=0.6)
        return DetectionResult(
            width=decoded.width,
            height=decoded.height,
            inference_ms=1.0,
            detections=[Detection(label="cat", class_id=0, confidence=0.9, box=box)],
        )


def encode(width: int, height: int, fmt: str = "JPEG", **kwargs) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (127, 127, 127)).save(buffer, fmt, **kwargs)
    return buffer.getvalue()


@pytest.fixture
def config(tmp_path) -> Settings:
    (tmp_path / "fake.onnx").write_bytes(b"onnx")
    return Settings(
        model_name="fake",
        models_dir=tmp_path,
        max_image_mb=0.05,
        max_image_pixels=1_000_000,
        max_streams=2,
        stream_idle_timeout=0.5,
    )


@pytest.fixture
def client(config: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(config, detector_factory=FakeDetector)) as test_client:
        yield test_client


@pytest.fixture
def jpeg() -> bytes:
    return encode(64, 48)

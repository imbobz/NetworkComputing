import asyncio
import logging
import math
import time
from typing import Literal, Protocol

import numpy as np

from .batcher import Batcher
from .config import Settings
from .imaging import ImageTooLargeError, InvalidImageError, decode, letterbox, unletterbox
from .metrics import IMAGES, OBJECTS, PREPROCESS_SECONDS
from .model import OnnxModel, load_model
from .schemas import Box, Detection, DetectionResult, ModelInfo

log = logging.getLogger(__name__)

Source = Literal["rest", "stream"]

__all__ = ["Detector", "DetectorProtocol", "ImageTooLargeError", "InvalidImageError"]


class DetectorProtocol(Protocol):
    info: ModelInfo

    async def detect(self, data: bytes, source: Source = "rest") -> DetectionResult: ...

    async def serve(self) -> None:
        """Background work for the app's lifetime (cancelled on shutdown)."""
        ...


class Detector:
    def __init__(self, config: Settings) -> None:
        self._config = config
        log.info("Loading %s", config.model_path)
        self.model: OnnxModel = load_model(
            config.model_path, device=config.device, threads=config.threads
        )
        size = config.image_size
        # Square photos and 16:9 frames (rectangular inference): the common input shapes.
        self.model.warm_up((size, size), (math.ceil(size * 9 / 16 / 32) * 32, size))
        self._batcher = Batcher(
            self.model.run, max_batch=config.max_batch, max_wait=config.batch_wait_ms / 1000
        )
        self.info = ModelInfo(
            name=config.model_name,
            device=self.model.device,
            labels=self.model.labels,
            input_size=size,
            version=self.model.version,
            size_bytes=self.model.size_bytes,
            url=f"/api/model/file?v={self.model.version}",
        )
        log.info("Model ready on %s (%d classes)", self.info.device, len(self.info.labels))

    async def serve(self) -> None:
        await self._batcher.run_forever()

    def _prepare(self, data: bytes):
        with PREPROCESS_SECONDS.time():
            decoded = decode(
                data, max_pixels=self._config.max_image_pixels, target=self._config.image_size
            )
            tensor, box = letterbox(decoded.image, self._config.image_size)
        return decoded, tensor, box

    def _to_result(self, decoded, rows: np.ndarray, box, elapsed: float) -> DetectionResult:
        labels = self.model.labels
        kept = unletterbox(rows, box, self._config.confidence).tolist()
        detections = [
            Detection(
                label=labels[int(cls)],
                class_id=int(cls),
                confidence=round(score, 4),
                box=Box(x1=x1, y1=y1, x2=x2, y2=y2),
            )
            for x1, y1, x2, y2, score, cls in kept
        ]
        for d in detections:
            OBJECTS.labels(d.label).inc()
        return DetectionResult(
            width=decoded.width,
            height=decoded.height,
            inference_ms=round(elapsed * 1000, 2),
            detections=detections,
        )

    async def detect(self, data: bytes, source: Source = "rest") -> DetectionResult:
        start = time.perf_counter()
        try:
            decoded, tensor, box = await asyncio.to_thread(self._prepare, data)
        except ImageTooLargeError:
            IMAGES.labels(source, "too_large").inc()
            raise
        except InvalidImageError:
            IMAGES.labels(source, "invalid").inc()
            raise
        rows = await self._batcher.submit(tensor)
        result = self._to_result(decoded, rows, box, time.perf_counter() - start)
        IMAGES.labels(source, "ok").inc()
        return result

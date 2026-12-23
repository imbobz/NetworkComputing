"""Blocking engines, owned by a single inference executor thread."""

import time

from PIL import Image

from shared.schemas import Detection

CALIBRATION_RUNS = 5


class SimulatedEngine:
    """Artificial latency and a marked box; this does not recognize objects."""

    def __init__(self, delay_ms: float):
        self.delay_ms = delay_ms
        self.calibrated_ms = delay_ms

    def predict(self, image: Image.Image) -> list[Detection]:
        time.sleep(self.delay_ms / 1000)
        width, height = image.size
        return [
            Detection(
                label="SIMULATED",
                class_id=0,
                confidence=1,
                bbox=(width * 0.25, height * 0.25, width * 0.75, height * 0.75),
            )
        ]


class YoloEngine:
    def __init__(self, model: str, device: str, confidence: float, image_size: int):
        try:
            from ultralytics import YOLO
        except ImportError as exc:
            raise RuntimeError('Install YOLO support: pip install -e ".[yolo]"') from exc
        self.model = YOLO(model)
        self.device = device
        self.confidence = confidence
        self.image_size = image_size
        # Load kernels and allocate model memory before registering readiness, then time a few
        # warm predictions: the scheduler starts from this measured cost instead of a guess.
        warm = Image.new("RGB", (image_size, image_size))
        self.predict(warm)
        samples = []
        for _ in range(CALIBRATION_RUNS):
            started = time.monotonic()
            self.predict(warm)
            samples.append((time.monotonic() - started) * 1000)
        self.calibrated_ms = sorted(samples)[len(samples) // 2]

    def predict(self, image: Image.Image) -> list[Detection]:
        result = self.model.predict(
            image, device=self.device, conf=self.confidence, imgsz=self.image_size, verbose=False
        )[0]
        if result.boxes is None:
            return []
        coordinates = result.boxes.xyxy.cpu().tolist()
        confidences = result.boxes.conf.cpu().tolist()
        classes = result.boxes.cls.cpu().tolist()
        return [
            Detection(
                label=result.names[int(class_id)],
                class_id=int(class_id),
                confidence=confidence,
                bbox=tuple(box),
            )
            for box, confidence, class_id in zip(coordinates, confidences, classes, strict=True)
        ]

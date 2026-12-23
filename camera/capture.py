"""Continuously capture into one replaceable slot so slow inference drops old frames."""

import threading
import time
from dataclasses import dataclass


@dataclass
class Frame:
    frame_id: int
    captured_at: float
    image: object


class LatestCapture:
    def __init__(self, source: str, width: int = 640):
        import cv2

        self.cv2 = cv2
        self.source = int(source) if source.isdecimal() else source
        self.capture = cv2.VideoCapture(self.source)
        if not self.capture.isOpened():
            self.capture.release()
            raise RuntimeError(f"Cannot open camera/video source: {source}")
        self.width = width
        self.condition = threading.Condition()
        self.latest: Frame | None = None
        self.stopped = threading.Event()
        self.done = False
        self.thread = threading.Thread(target=self._read, name="latest-frame", daemon=True)
        self.thread.start()

    def _read(self):
        fps = self.capture.get(self.cv2.CAP_PROP_FPS)
        interval = 1 / fps if isinstance(self.source, str) and 0 < fps <= 240 else 0
        next_frame = time.monotonic()
        frame_id = 0
        try:
            while not self.stopped.is_set():
                if interval and self.stopped.wait(max(0, next_frame - time.monotonic())):
                    break
                success, image = self.capture.read()
                captured = time.monotonic()
                if not success:
                    break
                height, width = image.shape[:2]
                if width > self.width:
                    image = self.cv2.resize(image, (self.width, round(height * self.width / width)))
                with self.condition:
                    self.latest = Frame(frame_id, captured, image)
                    self.condition.notify_all()
                frame_id += 1
                next_frame += interval
        finally:
            self.capture.release()
            with self.condition:
                self.done = True
                self.condition.notify_all()

    def next(self, after_id: int, timeout: float = 2) -> Frame | None:
        with self.condition:
            self.condition.wait_for(
                lambda: self.done or (self.latest is not None and self.latest.frame_id > after_id),
                timeout=timeout,
            )
            if self.latest is not None and self.latest.frame_id > after_id:
                return self.latest
            return None

    def close(self):
        self.stopped.set()
        self.thread.join(timeout=3)

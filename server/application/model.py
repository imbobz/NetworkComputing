import ast
import hashlib
import logging
from pathlib import Path

import numpy as np
import onnxruntime as ort

from .export import export

log = logging.getLogger(__name__)
ort.set_default_logger_severity(3)  # errors only (no telemetry / provider chatter)

PROVIDERS = {
    "cpu": ["CPUExecutionProvider"],
    "cuda": ["CUDAExecutionProvider", "CPUExecutionProvider"],
    "tensorrt": ["TensorrtExecutionProvider", "CUDAExecutionProvider", "CPUExecutionProvider"],
}


def _providers(device: str) -> list[str]:
    available = ort.get_available_providers()
    if device:
        if device not in PROVIDERS:
            raise ValueError(f"Unknown device {device!r}, expected one of {sorted(PROVIDERS)}.")
        wanted = PROVIDERS[device]
    else:
        wanted = PROVIDERS["cuda"] if "CUDAExecutionProvider" in available else PROVIDERS["cpu"]
    if any(p.startswith(("CUDA", "Tensorrt")) for p in wanted) and hasattr(ort, "preload_dlls"):
        ort.preload_dlls()  # CUDA/cuDNN come from pip wheels (onnxruntime-gpu[cuda,cudnn])
    return [p for p in wanted if p in available] or ["CPUExecutionProvider"]


class OnnxModel:
    """A YOLO model exported with NMS: `(batch, 3, h, w)` -> `(batch, 300, 6)`."""

    def __init__(self, path: Path, *, device: str = "", threads: int = 0) -> None:
        options = ort.SessionOptions()
        options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        options.intra_op_num_threads = threads

        self.path = path
        self.session = ort.InferenceSession(path, options, providers=_providers(device))
        self.input_name = self.session.get_inputs()[0].name

        meta = self.session.get_modelmeta().custom_metadata_map
        names: dict[int, str] = ast.literal_eval(meta.get("names", "{}"))
        self.labels = [names[i] for i in sorted(names)]
        self.device = self.session.get_providers()[0].removesuffix("ExecutionProvider").lower()
        self.version = hashlib.sha256(path.read_bytes()).hexdigest()[:12]
        self.size_bytes = path.stat().st_size

    def run(self, batch: np.ndarray) -> np.ndarray:
        return self.session.run(None, {self.input_name: batch})[0]

    def warm_up(self, *shapes: tuple[int, int]) -> None:
        for height, width in shapes:
            self.run(np.zeros((1, 3, height, width), np.float32))


def load_model(path: Path, *, device: str, threads: int) -> OnnxModel:
    if not path.exists():
        log.info("%s not found, exporting it", path)
        try:
            export(path.stem, path.parent)
        except ImportError as exc:  # export tools not installed (e.g. runtime image)
            raise FileNotFoundError(
                f"{path} not found. Export it with `uv run --group export export-model "
                f"{path.stem} --out {path.parent}`."
            ) from exc
    return OnnxModel(path, device=device, threads=threads)

"""Export Ultralytics weights to ONNX: `export-model [name-or-path.pt] [--out models]`.

The exported graph includes NMS and accepts any batch size and image size, so the server and the
browser both get final boxes `[x1, y1, x2, y2, score, class]` straight from the model.
Needs the `export` dependency group (PyTorch + Ultralytics); the server itself does not.
"""

import argparse
import logging
import os
import shutil
from pathlib import Path

log = logging.getLogger(__name__)

EXPORT_CONFIDENCE = 0.2  # floor baked into the graph; the server filters above it


def export(weights: str, out_dir: Path, image_size: int = 640) -> Path:
    os.environ.setdefault("YOLO_AUTOINSTALL", "false")
    from ultralytics import YOLO, settings

    settings.update(sync=False)
    out_dir.mkdir(parents=True, exist_ok=True)
    source = Path(weights)
    if source.suffix != ".pt":
        source = source.with_suffix(".pt")
    if not source.is_absolute() and source.parent == Path():
        source = out_dir / source  # official weights are downloaded there

    log.info("Exporting %s to ONNX", source)
    exported = YOLO(str(source)).export(
        format="onnx",
        imgsz=image_size,
        dynamic=True,
        nms=True,
        conf=EXPORT_CONFIDENCE,
        simplify=True,
        batch=8,
    )
    target = out_dir / f"{source.stem}.onnx"
    if Path(exported).resolve() != target.resolve():
        shutil.move(exported, target)
    return target


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("weights", nargs="?", default="yolo26n", help="name or path of a .pt")
    parser.add_argument("--out", type=Path, default=Path("models"))
    parser.add_argument("--image-size", type=int, default=640)
    args = parser.parse_args()
    print(export(args.weights, args.out, args.image_size))


if __name__ == "__main__":
    main()

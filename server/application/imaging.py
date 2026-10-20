"""Image decoding and YOLO pre/post-processing (pure numpy + Pillow, no PyTorch)."""

import io
import math
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

PAD_VALUE = 114  # same grey as Ultralytics' letterbox
STRIDE = 32


class InvalidImageError(ValueError):
    pass


class ImageTooLargeError(InvalidImageError):
    pass


@dataclass(frozen=True, slots=True)
class Decoded:
    image: Image.Image
    # Size of the original picture (after EXIF rotation): what the client displays.
    width: int
    height: int


@dataclass(frozen=True, slots=True)
class Letterbox:
    """How an image was fitted into the network input, to map boxes back."""

    scale: float
    pad_x: int
    pad_y: int
    width: int  # decoded image size
    height: int


def decode(data: bytes, *, max_pixels: int, target: int) -> Decoded:
    """Decode an untrusted image safely and cheaply.

    The dimensions are read from the header and checked *before* decoding, so a tiny file
    declaring a huge picture cannot exhaust memory. JPEGs are decoded directly at a reduced
    scale close to `target` (DCT scaling), much faster than decoding then shrinking.
    """
    try:
        image = Image.open(io.BytesIO(data))
        width, height = image.size
        if width * height > max_pixels:
            raise ImageTooLargeError(
                f"Image too large ({width}x{height}), limit is {max_pixels:,} pixels."
            )
        image.draft("RGB", (target, target))
        drafted = image.size
        image = ImageOps.exif_transpose(image)
        if image.size != drafted:  # rotated by 90°: the original orientation swaps too
            width, height = height, width
        return Decoded(image.convert("RGB"), width, height)
    except InvalidImageError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise InvalidImageError("Unsupported or corrupted image.") from exc


def letterbox(image: Image.Image, size: int) -> tuple[np.ndarray, Letterbox]:
    """Resize to fit `size` and pad to the next multiple of the stride (rectangular inference).

    A 16:9 frame becomes 640x384 instead of 640x640: ~40% less compute for the same result.
    Returns a CHW float32 tensor in [0, 1].
    """
    width, height = image.size
    scale = min(size / width, size / height)
    new_w, new_h = max(1, round(width * scale)), max(1, round(height * scale))
    canvas_w = math.ceil(new_w / STRIDE) * STRIDE
    canvas_h = math.ceil(new_h / STRIDE) * STRIDE
    pad_x, pad_y = (canvas_w - new_w) // 2, (canvas_h - new_h) // 2

    resized = image.resize((new_w, new_h), Image.Resampling.BILINEAR, reducing_gap=2.0)
    canvas = Image.new("RGB", (canvas_w, canvas_h), (PAD_VALUE,) * 3)
    canvas.paste(resized, (pad_x, pad_y))

    tensor = np.asarray(canvas, dtype=np.float32).transpose(2, 0, 1) * (1 / 255)
    return np.ascontiguousarray(tensor), Letterbox(scale, pad_x, pad_y, width, height)


def unletterbox(rows: np.ndarray, box: Letterbox, min_score: float) -> np.ndarray:
    """Model output rows `[x1, y1, x2, y2, score, class]` (input pixels) -> boxes normalised to
    the original image, keeping rows with `score >= min_score`."""
    rows = rows[rows[:, 4] >= min_score]
    xyxy = rows[:, :4].copy()
    xyxy[:, [0, 2]] = ((xyxy[:, [0, 2]] - box.pad_x) / box.scale).clip(0, box.width) / box.width
    xyxy[:, [1, 3]] = ((xyxy[:, [1, 3]] - box.pad_y) / box.scale).clip(0, box.height) / box.height
    return np.concatenate([xyxy, rows[:, 4:6]], axis=1)

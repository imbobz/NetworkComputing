import io

import numpy as np
import pytest
from PIL import Image

from application.imaging import (
    ImageTooLargeError,
    InvalidImageError,
    Letterbox,
    decode,
    letterbox,
    unletterbox,
)

from .conftest import encode


def test_decode_reads_size() -> None:
    decoded = decode(encode(320, 200), max_pixels=10**6, target=640)
    assert (decoded.width, decoded.height) == (320, 200)


def test_decode_rejects_garbage() -> None:
    with pytest.raises(InvalidImageError):
        decode(b"not an image", max_pixels=10**6, target=640)


def test_decode_checks_pixels_before_decoding() -> None:
    with pytest.raises(ImageTooLargeError):
        decode(encode(3000, 3000, "PNG"), max_pixels=10**6, target=640)


def test_decode_shrinks_big_jpegs_while_decoding() -> None:
    decoded = decode(encode(4000, 3000), max_pixels=20 * 10**6, target=640)
    assert (decoded.width, decoded.height) == (4000, 3000)  # reported size: the original
    assert max(decoded.image.size) < 4000  # pixels actually decoded: much fewer


def test_decode_applies_exif_rotation() -> None:
    buffer = io.BytesIO()
    exif = Image.Exif()
    exif[0x0112] = 6  # orientation: rotate 90° clockwise
    Image.new("RGB", (300, 100)).save(buffer, "JPEG", exif=exif)
    decoded = decode(buffer.getvalue(), max_pixels=10**6, target=640)
    assert (decoded.width, decoded.height) == (100, 300)
    assert decoded.image.size == (100, 300)


def test_letterbox_is_rectangular() -> None:
    tensor, box = letterbox(Image.new("RGB", (1280, 720)), 640)
    assert tensor.shape == (3, 384, 640)  # 360 padded to the next multiple of 32
    assert tensor.dtype == np.float32
    assert (box.scale, box.pad_x, box.pad_y) == (0.5, 0, 12)


def test_unletterbox_maps_back_and_filters() -> None:
    box = Letterbox(scale=0.5, pad_x=0, pad_y=12, width=1280, height=720)
    rows = np.array(
        [
            [0, 12, 320, 192, 0.9, 3],  # top-left quarter of the image
            [0, 0, 10, 10, 0.1, 1],  # below the threshold
            [-5, 0, 700, 400, 0.5, 2],  # overflows: clipped
        ],
        np.float32,
    )
    out = unletterbox(rows, box, min_score=0.25)
    np.testing.assert_allclose(out[0], [0, 0, 0.5, 0.5, 0.9, 3], atol=1e-6)
    np.testing.assert_allclose(out[1, :4], [0, 0, 1, 1], atol=1e-6)
    assert len(out) == 2

import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from compressed_image_relay import decode_compressed_image  # noqa: E402


def test_decode_valid_jpeg_roundtrip():
    img = np.zeros((48, 64, 3), dtype=np.uint8)
    img[:, :] = (10, 120, 230)
    ok, enc = cv2.imencode('.jpg', img, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
    assert ok
    decoded = decode_compressed_image(bytes(enc))
    assert decoded is not None
    assert decoded.shape == (48, 64, 3)


def test_decode_empty_and_corrupt_returns_none():
    assert decode_compressed_image(b'') is None
    assert decode_compressed_image(None) is None
    assert decode_compressed_image(b'not-a-valid-jpeg-payload') is None

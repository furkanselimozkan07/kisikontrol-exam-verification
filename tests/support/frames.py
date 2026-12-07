"""Helpers that turn public-domain portraits into webcam-like 640x480 JPEG frames."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "tests" / "assets"
MODELS = ROOT / "models"

_detector: cv2.FaceDetectorYN | None = None


def _largest_face(img: np.ndarray) -> tuple[float, float, float, float]:
    global _detector
    if _detector is None:
        _detector = cv2.FaceDetectorYN.create(
            str(MODELS / "face_detection_yunet_2023mar.onnx"), "", (320, 320), 0.7, 0.3, 5000
        )
    h, w = img.shape[:2]
    _detector.setInputSize((w, h))
    _, faces = _detector.detect(img)
    if faces is None or len(faces) == 0:
        raise ValueError("no face in source image")
    x, y, fw, fh = max(faces, key=lambda f: f[2] * f[3])[:4]
    return float(x), float(y), float(fw), float(fh)


def webcam_frame(
    name: str,
    *,
    face_width: int = 160,
    dx: float = 0.0,
    dy: float = 0.0,
    zoom: float = 1.0,
    brightness: float = 1.0,
    size: tuple[int, int] = (640, 480),
) -> np.ndarray:
    """Crop a portrait so the face is about ``face_width`` pixels wide in a 640x480 frame.

    ``dx``/``dy`` shift the face (pixels) and ``zoom`` scales it, to simulate a person
    moving slightly in front of a webcam.
    """
    img = cv2.imread(str(ASSETS / name))
    if img is None:
        raise FileNotFoundError(name)
    x, y, fw, fh = _largest_face(img)
    out_w, out_h = size
    scale = face_width * zoom / fw
    cx, cy = x + fw / 2, y + fh / 2
    # Affine map: source face centre -> slightly above the frame centre.
    m = np.array(
        [
            [scale, 0, out_w / 2 + dx - cx * scale],
            [0, scale, out_h * 0.45 + dy - cy * scale],
        ],
        dtype=np.float64,
    )
    frame = cv2.warpAffine(img, m, (out_w, out_h), borderMode=cv2.BORDER_REPLICATE)
    if brightness != 1.0:
        frame = cv2.convertScaleAbs(frame, alpha=brightness, beta=0)
    return frame


def side_by_side(left: np.ndarray, right: np.ndarray) -> np.ndarray:
    h = 480
    lw = cv2.resize(left, (320, h))
    rw = cv2.resize(right, (320, h))
    return np.hstack([lw, rw])


def jpeg(img: np.ndarray, quality: int = 75) -> bytes:
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])
    assert ok
    return buf.tobytes()


def blank(value: int = 0, size: tuple[int, int] = (640, 480)) -> np.ndarray:
    return np.full((size[1], size[0], 3), value, dtype=np.uint8)


def assets_available() -> bool:
    return all((ASSETS / n).is_file() for n in ("person_a_1.jpg", "person_b.jpg", "group_4.jpg"))


def models_available() -> bool:
    return (MODELS / "face_recognition_sface_2021dec.onnx").is_file()

"""Builds a Y4M video that Chromium plays as a fake webcam (--use-file-for-fake-video-capture).

Timeline of one loop (seconds), designed to walk through the main scenarios:
  0-14  person A, moving naturally         -> verification, normal exam work
  14-20 empty room                          -> USER_MISSING after 3 s
  20-26 person A                            -> USER_MISSING ends
  26-31 person A and person B               -> MULTIPLE_FACES after 2 s
  31-36 person A
"""

from __future__ import annotations

import math
import random
from pathlib import Path

import cv2
import numpy as np

from support.frames import webcam_frame

FPS = 10
W, H = 640, 480


def _empty_room(rng: random.Random) -> np.ndarray:
    y = np.linspace(150, 110, H, dtype=np.float32)[:, None]
    img = np.repeat(np.repeat(y, W, axis=1)[:, :, None], 3, axis=2)
    img[:, :, 0] *= 0.9
    noise = np.array([[rng.gauss(0, 2)]], dtype=np.float32)
    return np.clip(img + noise, 0, 255).astype(np.uint8)


def _person(name: str, t: float, rng: random.Random, **kw: float) -> np.ndarray:
    dx = 8 * math.sin(t * 1.3) + rng.uniform(-1.5, 1.5) + kw.pop("dx", 0.0)
    dy = 5 * math.sin(t * 0.9) + rng.uniform(-1.0, 1.0)
    zoom = 1 + 0.03 * math.sin(t * 0.7)
    return webcam_frame(name, dx=dx, dy=dy, zoom=zoom, **kw)


def frame_at(t: float, rng: random.Random) -> np.ndarray:
    if 14 <= t < 20:
        return _empty_room(rng)
    if 26 <= t < 31:
        a = _person("person_a_1.jpg", t, rng, face_width=120, dx=-150)
        b = _person("person_b.jpg", t, rng, face_width=120, dx=150)
        return np.hstack([a[:, : W // 2], b[:, W // 2 :]])
    return _person("person_a_1.jpg", t, rng)


def write_y4m(path: Path, seconds: float = 36.0) -> Path:
    rng = random.Random(7)
    with path.open("wb") as fh:
        fh.write(f"YUV4MPEG2 W{W} H{H} F{FPS}:1 Ip A1:1 C420jpeg\n".encode())
        for i in range(int(seconds * FPS)):
            yuv = cv2.cvtColor(frame_at(i / FPS, rng), cv2.COLOR_BGR2YUV_I420)
            fh.write(b"FRAME\n")
            fh.write(yuv.tobytes())
    return path


def official_photo(path: Path) -> Path:
    """An ID-style photo of person A taken from a *different* portrait."""
    img = webcam_frame("person_a_2.jpg", face_width=200, size=(480, 600))
    cv2.imwrite(str(path), img, [cv2.IMWRITE_JPEG_QUALITY, 92])
    return path

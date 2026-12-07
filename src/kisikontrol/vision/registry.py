"""Model files: where they come from, their licence and their SHA-256 (ADR-0004, ADR-0005).

Models are not committed to git; ``tools/download_models.py`` fetches and verifies them.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class ModelSpec:
    key: str
    filename: str
    url: str
    sha256: str
    size: int
    license: str
    purpose: str


MODELS: tuple[ModelSpec, ...] = (
    ModelSpec(
        key="yunet",
        filename="face_detection_yunet_2023mar.onnx",
        url="https://huggingface.co/opencv/face_detection_yunet/resolve/main/face_detection_yunet_2023mar.onnx",
        sha256="8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
        size=232_589,
        license="MIT (OpenCV Zoo)",
        purpose="face detection + 5 landmarks",
    ),
    ModelSpec(
        key="sface",
        filename="face_recognition_sface_2021dec.onnx",
        url="https://huggingface.co/opencv/face_recognition_sface/resolve/main/face_recognition_sface_2021dec.onnx",
        sha256="0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
        size=38_696_353,
        license="Apache-2.0 (OpenCV Zoo)",
        purpose="128-d face embedding",
    ),
    ModelSpec(
        key="minifasnet_v2",
        filename="minifasnet_v2.onnx",
        url="https://huggingface.co/yakhyo/uniface-weights/resolve/main/minifasnet_v2.onnx",
        sha256="b32929adc2d9c34b9486f8c4c7bc97c1b69bc0ea9befefc380e4faae4e463907",
        size=1_743_581,
        license="Apache-2.0 (minivision-ai Silent-Face-Anti-Spoofing)",
        purpose="presentation attack detection, crop scale 2.7",
    ),
    ModelSpec(
        key="minifasnet_v1se",
        filename="minifasnet_v1se.onnx",
        url="https://huggingface.co/yakhyo/uniface-weights/resolve/main/minifasnet_v1se.onnx",
        sha256="ebab7f90c7833fbccd46d3a555410e78d969db5438e169b6524be444862b3676",
        size=1_742_335,
        license="Apache-2.0 (minivision-ai Silent-Face-Anti-Spoofing)",
        purpose="presentation attack detection, crop scale 4.0",
    ),
)

BY_KEY = {m.key: m for m in MODELS}


def model_path(model_dir: str | Path, key: str) -> Path:
    return Path(model_dir) / BY_KEY[key].filename


def missing_models(model_dir: str | Path, *, liveness: bool = True) -> list[ModelSpec]:
    needed = [m for m in MODELS if liveness or not m.key.startswith("minifasnet")]
    return [m for m in needed if not (Path(model_dir) / m.filename).is_file()]

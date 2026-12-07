"""Frame analysis with OpenCV YuNet + SFace and MiniFASNet (ONNX Runtime).

``FaceAnalyzer.analyze`` turns JPEG bytes into a :class:`FrameObservation`. The
observation carries boxes, landmarks, similarity scores and a 128-d embedding per face,
but **no pixels**: images never leave this module (ADR-0006).

Instances are not thread-safe; each inference worker process owns one.
"""

from __future__ import annotations

import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import numpy.typing as npt
import onnxruntime as ort

from kisikontrol.vision.registry import model_path

Embedding = npt.NDArray[np.float32]
Image = npt.NDArray[np.uint8]


class FrameDecodeError(ValueError):
    """The bytes are not a decodable JPEG/PNG image."""


@dataclass(frozen=True, slots=True)
class AnalyzerSettings:
    max_width: int = 640
    score_threshold: float = 0.8
    nms_threshold: float = 0.3
    max_embedded_faces: int = 3
    liveness: bool = True


@dataclass(slots=True)
class FaceObservation:
    box: tuple[float, float, float, float]
    """x, y, w, h in pixels of the (possibly downscaled) frame."""
    score: float
    landmarks: tuple[tuple[float, float], ...]
    """Right eye, left eye, nose tip, mouth right, mouth left (pixels)."""
    yaw_ratio: float
    """Signed nose offset from the eye midpoint, relative to the eye distance."""
    embedding: Embedding | None = None
    similarity: float | None = None
    """Highest cosine similarity to the given references."""
    sharpness: float | None = None


@dataclass(slots=True)
class FrameObservation:
    width: int
    height: int
    brightness: float
    faces: list[FaceObservation] = field(default_factory=list)
    primary: int | None = None
    """Index of the face judged as the examinee (best match, else largest)."""
    spoof_probability: float | None = None
    """MiniFASNet spoof probability of the primary face (None if not computed)."""
    timings_ms: dict[str, float] = field(default_factory=dict)

    @property
    def primary_face(self) -> FaceObservation | None:
        return None if self.primary is None else self.faces[self.primary]


def decode_image(data: bytes, max_width: int) -> Image:
    if not data:
        raise FrameDecodeError("empty image")
    buf = np.frombuffer(data, dtype=np.uint8)
    img = cv2.imdecode(buf, cv2.IMREAD_COLOR)
    if img is None or img.size == 0:
        raise FrameDecodeError("image could not be decoded")
    h, w = img.shape[:2]
    if w > max_width:
        scale = max_width / w
        img = cv2.resize(img, (max_width, max(1, round(h * scale))), interpolation=cv2.INTER_AREA)
    return np.ascontiguousarray(np.asarray(img, dtype=np.uint8))


def brightness(img: Image) -> float:
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return float(gray.mean())


def sharpness(face_crop: Image) -> float:
    gray = cv2.cvtColor(face_crop, cv2.COLOR_BGR2GRAY)
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def yaw_ratio(landmarks: Sequence[tuple[float, float]]) -> float:
    (rx, ry), (lx, ly), (nx, _ny) = landmarks[0], landmarks[1], landmarks[2]
    eye_dist = float(np.hypot(lx - rx, ly - ry))
    if eye_dist < 1e-6:
        return 0.0
    return (nx - (rx + lx) / 2.0) / eye_dist


def _normalize(v: npt.NDArray[np.floating]) -> Embedding:
    v = np.asarray(v, dtype=np.float32).reshape(-1)
    n = float(np.linalg.norm(v))
    return v / n if n > 0 else v


class _AntiSpoof:
    """MiniFASNet V2 (scale 2.7) + V1SE (scale 4.0); softmax averaged; class 1 = live."""

    def __init__(self, model_dir: Path) -> None:
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 1
        opts.inter_op_num_threads = 1
        opts.log_severity_level = 3
        self._models = [
            (
                ort.InferenceSession(
                    str(model_path(model_dir, key)), opts, providers=["CPUExecutionProvider"]
                ),
                scale,
            )
            for key, scale in (("minifasnet_v2", 2.7), ("minifasnet_v1se", 4.0))
        ]

    @staticmethod
    def _crop(img: Image, box: tuple[float, float, float, float], scale: float) -> Image:
        src_h, src_w = img.shape[:2]
        x, y, bw, bh = box
        if bw <= 0 or bh <= 0:
            raise ValueError("invalid box")
        scale = min((src_h - 1) / bh, (src_w - 1) / bw, scale)
        nw, nh = bw * scale, bh * scale
        cx, cy = x + bw / 2, y + bh / 2
        x1, y1 = max(0, int(cx - nw / 2)), max(0, int(cy - nh / 2))
        x2, y2 = min(src_w - 1, int(cx + nw / 2)), min(src_h - 1, int(cy + nh / 2))
        crop = img[y1 : y2 + 1, x1 : x2 + 1]
        return np.asarray(cv2.resize(crop, (80, 80)), dtype=np.uint8)

    def spoof_probability(self, img: Image, box: tuple[float, float, float, float]) -> float:
        total = np.zeros(3, dtype=np.float64)
        for session, scale in self._models:
            tensor = self._crop(img, box, scale).astype(np.float32).transpose(2, 0, 1)[None]
            logits = session.run(None, {session.get_inputs()[0].name: tensor})[0][0]
            exp = np.exp(logits - logits.max())
            total += exp / exp.sum()
        probs = total / len(self._models)
        return float(1.0 - probs[1])


class FaceAnalyzer:
    def __init__(self, model_dir: str | Path, settings: AnalyzerSettings | None = None) -> None:
        self.settings = settings or AnalyzerSettings()
        model_dir = Path(model_dir)
        self._detector = cv2.FaceDetectorYN.create(
            str(model_path(model_dir, "yunet")),
            "",
            (320, 320),
            self.settings.score_threshold,
            self.settings.nms_threshold,
            5000,
        )
        self._recognizer = cv2.FaceRecognizerSF.create(str(model_path(model_dir, "sface")), "")
        self._antispoof = _AntiSpoof(model_dir) if self.settings.liveness else None

    def _detect(self, img: Image) -> list[FaceObservation]:
        h, w = img.shape[:2]
        self._detector.setInputSize((w, h))
        _, detected = self._detector.detect(img)
        raw: Any = detected  # None when no face is found (the OpenCV stubs omit this)
        faces: list[FaceObservation] = []
        if raw is None:
            return faces
        for row in raw:
            box = (float(row[0]), float(row[1]), float(row[2]), float(row[3]))
            lms = tuple((float(row[4 + 2 * i]), float(row[5 + 2 * i])) for i in range(5))
            faces.append(FaceObservation(box, float(row[14]), lms, yaw_ratio(lms)))
        faces.sort(key=lambda f: f.box[2] * f.box[3], reverse=True)
        return faces

    def analyze(self, data: bytes, references: Sequence[Embedding] = ()) -> FrameObservation:
        t0 = time.perf_counter()
        img = decode_image(data, self.settings.max_width)
        t1 = time.perf_counter()
        obs = FrameObservation(width=img.shape[1], height=img.shape[0], brightness=brightness(img))
        obs.faces = self._detect(img)
        t2 = time.perf_counter()

        refs = [_normalize(r) for r in references]
        for face in obs.faces[: self.settings.max_embedded_faces]:
            row = np.array(
                [*face.box, *(c for p in face.landmarks for c in p), face.score], np.float32
            )
            aligned = self._recognizer.alignCrop(img, row)
            aligned_u8 = np.asarray(aligned, dtype=np.uint8)
            feature = self._recognizer.feature(aligned_u8)
            face.embedding = _normalize(np.asarray(feature, dtype=np.float32))
            face.sharpness = sharpness(aligned_u8)
            if refs:
                face.similarity = max(float(np.dot(face.embedding, r)) for r in refs)
        t3 = time.perf_counter()

        if obs.faces:
            if refs:
                scored = [i for i, f in enumerate(obs.faces) if f.similarity is not None]
                obs.primary = max(scored, key=lambda i: obs.faces[i].similarity or -1.0)
            else:
                obs.primary = 0
            if self._antispoof is not None:
                primary = obs.faces[obs.primary]
                obs.spoof_probability = self._antispoof.spoof_probability(img, primary.box)
        t4 = time.perf_counter()
        obs.timings_ms = {
            "decode": (t1 - t0) * 1000,
            "detect": (t2 - t1) * 1000,
            "embed": (t3 - t2) * 1000,
            "liveness": (t4 - t3) * 1000,
            "total": (t4 - t0) * 1000,
        }
        return obs

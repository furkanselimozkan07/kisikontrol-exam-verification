"""Turns a vision ``FrameObservation`` into a domain ``FrameAnalysis``.

This is where thresholds from the configuration meet model outputs, and where the two
liveness signals (texture model + frozen-scene detector) are combined.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from kisikontrol.domain.liveness import (
    StaticSceneDetector,
    StaticSceneSettings,
    combine_spoof_signals,
)
from kisikontrol.domain.models import FrameAnalysis, Tri
from kisikontrol.infra.config import Settings
from kisikontrol.vision.analyzer import Embedding, FaceObservation, FrameObservation


def calibrated_confidence(cosine: float, k: float, c0: float) -> float:
    """Map SFace cosine similarity to a 0..1 confidence (ADR-0004)."""
    return 1.0 / (1.0 + math.exp(-k * (cosine - c0)))


@dataclass(frozen=True, slots=True)
class Interpretation:
    analysis: FrameAnalysis
    primary_embedding: Embedding | None
    overlay: list[tuple[float, float, float, float, bool]]
    """Normalised face boxes for the student overlay: x, y, w, h, is_primary."""


class FrameInterpreter:
    def __init__(self, settings: Settings) -> None:
        self.s = settings
        self.static = StaticSceneDetector(
            StaticSceneSettings(
                window_s=settings.liveness.static_window_s,
                max_motion=settings.liveness.static_max_motion,
            )
        )

    def reset(self) -> None:
        self.static.reset()

    def _confidence(self, face: FaceObservation) -> float | None:
        if face.similarity is None:
            return None
        m = self.s.matching
        return calibrated_confidence(face.similarity, m.calibration_k, m.calibration_c0)

    def interpret(
        self, obs: FrameObservation, timestamp: float, references: Sequence[Embedding]
    ) -> Interpretation:
        q = self.s.quality
        lit = obs.brightness >= q.min_brightness
        primary = obs.primary_face

        overlay = [
            (
                f.box[0] / obs.width,
                f.box[1] / obs.height,
                f.box[2] / obs.width,
                f.box[3] / obs.height,
                i == obs.primary,
            )
            for i, f in enumerate(obs.faces)
        ]

        if primary is None:
            self.static.update(timestamp, None)
            analysis = FrameAnalysis(
                timestamp=timestamp,
                brightness=obs.brightness,
                lit=lit,
                face_count=0,
            )
            return Interpretation(analysis, None, overlay)

        # Scale-invariant size check: compare to a 640-pixel-wide frame.
        width_640 = primary.box[2] * (640.0 / max(1, obs.width))
        too_small = width_640 < q.min_face_px
        turned = abs(primary.yaw_ratio) > q.max_yaw_ratio
        sharp = primary.sharpness is not None and primary.sharpness >= q.min_face_sharpness
        quality_ok = not too_small and not turned and sharp

        confidences = [c for f in obs.faces if (c := self._confidence(f)) is not None]
        best = max(confidences) if confidences else None
        if not references or not quality_ok or best is None:
            identity = Tri.UNKNOWN
        else:
            identity = Tri.of(best >= self.s.matching.threshold)

        frozen = self.static.update(timestamp, primary.landmarks)
        if not self.s.liveness.enabled:
            spoof = Tri.FALSE
        elif too_small or obs.spoof_probability is None:
            spoof = Tri.UNKNOWN
        else:
            texture = Tri.of(obs.spoof_probability >= self.s.liveness.spoof_threshold)
            spoof = combine_spoof_signals(texture, frozen)

        analysis = FrameAnalysis(
            timestamp=timestamp,
            brightness=obs.brightness,
            lit=lit,
            face_count=len(obs.faces),
            face_quality_ok=quality_ok,
            face_too_small=too_small,
            identity=identity,
            confidence=best,
            spoof=spoof,
            looking_away=Tri.of(turned),
        )
        return Interpretation(analysis, primary.embedding, overlay)

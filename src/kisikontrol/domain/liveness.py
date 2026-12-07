"""Temporal liveness signal: a perfectly static face is not alive (ADR-0005).

The texture model (MiniFASNet, in the vision layer) catches most printed photos and
screens. This detector adds a second, independent signal: a real person is never
perfectly still, while a frozen virtual-camera image or a photo on a stand is.

It looks at the five facial landmarks over a sliding time window and measures how much
they moved relative to the inter-ocular distance. The threshold is intentionally tiny,
so normal stillness (sensor noise, breathing, micro head movements) never triggers it.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass

from kisikontrol.domain.models import Tri

Landmarks = tuple[tuple[float, float], ...]
"""Five (x, y) points in pixels: right eye, left eye, nose tip, mouth right, mouth left."""


@dataclass(frozen=True, slots=True)
class StaticSceneSettings:
    window_s: float = 3.0
    min_samples: int = 5
    max_motion: float = 0.004
    """Max landmark standard deviation, as a fraction of the inter-ocular distance,
    below which the face counts as frozen."""


class StaticSceneDetector:
    def __init__(self, settings: StaticSceneSettings | None = None) -> None:
        self.settings = settings or StaticSceneSettings()
        self._samples: deque[tuple[float, Landmarks]] = deque()

    def reset(self) -> None:
        self._samples.clear()

    def update(self, t: float, landmarks: Landmarks | None) -> Tri:
        """Add one observation; returns TRUE if frozen, FALSE if alive, UNKNOWN if unsure."""
        if landmarks is None or len(landmarks) < 2:
            # Face lost: a gap breaks the window, start again.
            self._samples.clear()
            return Tri.UNKNOWN
        self._samples.append((t, landmarks))
        while self._samples and t - self._samples[0][0] > self.settings.window_s:
            self._samples.popleft()
        span = t - self._samples[0][0]
        if len(self._samples) < self.settings.min_samples or span < self.settings.window_s * 0.6:
            return Tri.UNKNOWN
        return Tri.of(self.motion() < self.settings.max_motion)

    def motion(self) -> float:
        """Mean landmark standard deviation over the window, relative to eye distance."""
        if len(self._samples) < 2:
            return math.inf
        n_points = min(len(lm) for _, lm in self._samples)
        eye_distances = [math.dist(lm[0], lm[1]) for _, lm in self._samples]
        scale = sum(eye_distances) / len(eye_distances)
        if scale <= 0:
            return math.inf
        total = 0.0
        for i in range(n_points):
            xs = [lm[i][0] for _, lm in self._samples]
            ys = [lm[i][1] for _, lm in self._samples]
            total += math.hypot(_std(xs), _std(ys))
        return total / n_points / scale


def _std(values: list[float]) -> float:
    mean = sum(values) / len(values)
    return math.sqrt(sum((v - mean) ** 2 for v in values) / len(values))


def combine_spoof_signals(texture_spoof: Tri, frozen: Tri) -> Tri:
    """Spoof if either signal says so; live only if both agree it is live."""
    if Tri.TRUE in (texture_spoof, frozen):
        return Tri.TRUE
    if texture_spoof is Tri.FALSE and frozen is Tri.FALSE:
        return Tri.FALSE
    return Tri.UNKNOWN

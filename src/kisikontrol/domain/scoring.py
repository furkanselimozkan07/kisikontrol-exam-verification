"""Explainable integrity score for the proctor (0 = clean, 100 = very suspicious).

The score only helps the proctor *prioritise* which student to look at; it never makes
a decision (V-05). Every point can be traced back to a violation episode.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from kisikontrol.domain.models import ViolationCode


@dataclass(frozen=True, slots=True)
class Weight:
    base: float
    per_second: float


WEIGHTS: dict[ViolationCode, Weight] = {
    ViolationCode.IDENTITY_MISMATCH: Weight(35, 1.0),
    ViolationCode.SPOOFING_ATTEMPT: Weight(30, 1.0),
    ViolationCode.MULTIPLE_FACES: Weight(15, 0.5),
    ViolationCode.USER_MISSING: Weight(8, 0.3),
    ViolationCode.STREAM_INTERRUPTED: Weight(6, 0.2),
}

MAX_EPISODE_POINTS = 60.0


class RiskLevel(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


@dataclass(frozen=True, slots=True)
class Episode:
    code: ViolationCode
    duration_s: float


def episode_points(episode: Episode) -> float:
    w = WEIGHTS[episode.code]
    return min(MAX_EPISODE_POINTS, w.base + w.per_second * max(0.0, episode.duration_s))


def risk_score(episodes: list[Episode]) -> int:
    return round(min(100.0, sum(episode_points(e) for e in episodes)))


def risk_level(score: int) -> RiskLevel:
    if score >= 50:
        return RiskLevel.HIGH
    if score >= 20:
        return RiskLevel.MEDIUM
    return RiskLevel.LOW

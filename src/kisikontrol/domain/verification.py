"""Phase 1 - identity verification / enrollment (FR-VER-01 ... FR-VER-06, ADR-0010).

A frame is *good* when it is bright enough, shows exactly one judgeable face, the face
passes liveness and (when a reference exists) matches it. ``consecutive_frames`` good
frames in a row complete the phase. The tracker also chooses the hint shown to the
student and, on timeout, the most likely reason for failure.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from enum import Enum

from kisikontrol.domain.models import (
    FailureReason,
    FrameAnalysis,
    Hint,
    Tri,
    VerificationStatus,
)

_SPOOF = "SPOOF"


class VerificationKind(Enum):
    OFFICIAL_PHOTO = "OFFICIAL_PHOTO"
    """Match the official registry photo -> VERIFIED."""
    ENROLLMENT = "ENROLLMENT"
    """No reference: collect good frames to build a template -> ENROLLED."""
    REVERIFICATION = "REVERIFICATION"
    """After a stream reconnect: match the session template -> VERIFIED."""


@dataclass(frozen=True, slots=True)
class VerificationPolicy:
    consecutive_frames: int = 3
    timeout_s: float = 60.0
    require_liveness: bool = True


@dataclass(frozen=True, slots=True)
class Pending:
    hint: Hint


@dataclass(frozen=True, slots=True)
class Succeeded:
    status: VerificationStatus
    confidence: float | None
    frame_ids: tuple[int, ...]
    """Ids of the good frames; the caller averages their embeddings into a template."""


@dataclass(frozen=True, slots=True)
class Failed:
    reason: FailureReason
    best_confidence: float | None


Outcome = Pending | Succeeded | Failed


@dataclass(slots=True)
class _Streak:
    frame_ids: list[int] = field(default_factory=list)
    confidences: list[float] = field(default_factory=list)

    def clear(self) -> None:
        self.frame_ids.clear()
        self.confidences.clear()


class VerificationTracker:
    def __init__(self, policy: VerificationPolicy, kind: VerificationKind, started_at: float):
        if policy.consecutive_frames < 1:
            raise ValueError("consecutive_frames must be >= 1")
        self.policy = policy
        self.kind = kind
        self.started_at = started_at
        self.finished = False
        self._streak = _Streak()
        self._issues: Counter[str] = Counter()
        self._best_confidence: float | None = None

    @property
    def progress(self) -> float:
        """0..1 share of the consecutive good frames collected so far."""
        return min(1.0, len(self._streak.frame_ids) / self.policy.consecutive_frames)

    def _assess(self, a: FrameAnalysis) -> Hint | None:
        """Return the problem with this frame, or ``None`` if it is a good frame."""
        if not a.lit:
            return Hint.LOW_LIGHT
        if a.face_count == 0:
            return Hint.NO_FACE
        if a.face_count > 1:
            return Hint.MULTIPLE_FACES
        if a.face_too_small:
            return Hint.FACE_TOO_SMALL
        if a.looking_away is Tri.TRUE:
            return Hint.LOOK_AT_CAMERA
        if not a.face_quality_ok:
            return Hint.HOLD_STILL
        if self.policy.require_liveness and a.spoof is not Tri.FALSE:
            # Deliberately vague: the student is never told that spoofing was suspected.
            return Hint.HOLD_STILL
        if self.kind is not VerificationKind.ENROLLMENT and a.identity is not Tri.TRUE:
            return Hint.MATCHING
        return None

    def on_frame(self, a: FrameAnalysis, frame_id: int) -> Outcome:
        if self.finished:
            raise RuntimeError("verification already finished")
        timeout = self.on_tick(a.timestamp)
        if timeout is not None:
            return timeout

        if a.confidence is not None and (
            self._best_confidence is None or a.confidence > self._best_confidence
        ):
            self._best_confidence = a.confidence

        problem = self._assess(a)
        if problem is not None:
            self._streak.clear()
            # Remember *why* frames were rejected, to explain a timeout.
            spoof = problem is Hint.HOLD_STILL and a.spoof is Tri.TRUE
            self._issues[_SPOOF if spoof else problem.value] += 1
            return Pending(problem)

        self._streak.frame_ids.append(frame_id)
        if a.confidence is not None:
            self._streak.confidences.append(a.confidence)
        if len(self._streak.frame_ids) >= self.policy.consecutive_frames:
            self.finished = True
            confidences = self._streak.confidences
            confidence = sum(confidences) / len(confidences) if confidences else None
            status = (
                VerificationStatus.ENROLLED
                if self.kind is VerificationKind.ENROLLMENT
                else VerificationStatus.VERIFIED
            )
            return Succeeded(status, confidence, tuple(self._streak.frame_ids))
        return Pending(Hint.MATCHING)

    def on_tick(self, now: float) -> Failed | None:
        if self.finished or now - self.started_at < self.policy.timeout_s:
            return None
        self.finished = True
        return Failed(self._failure_reason(), self._best_confidence)

    def _failure_reason(self) -> FailureReason:
        if not self._issues:
            return FailureReason.TIMEOUT_NO_FACE
        dominant, _ = self._issues.most_common(1)[0]
        if dominant == Hint.LOW_LIGHT.value:
            return FailureReason.TIMEOUT_LOW_LIGHT
        if dominant in (Hint.NO_FACE.value, Hint.MULTIPLE_FACES.value, Hint.FACE_TOO_SMALL.value):
            return FailureReason.TIMEOUT_NO_FACE
        if dominant == _SPOOF:
            return FailureReason.LIVENESS_FAILED
        return FailureReason.TIMEOUT_NO_MATCH

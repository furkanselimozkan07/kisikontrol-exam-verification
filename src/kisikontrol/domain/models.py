"""Value objects and enumerations shared by the whole domain layer.

Everything here is plain, immutable data. No pixels ever enter the domain:
the vision layer reduces each camera frame to a :class:`FrameAnalysis`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, StrEnum


class Tri(Enum):
    """Three-valued frame decision (ADR-0007).

    ``UNKNOWN`` means "this frame cannot tell" (too dark, too blurry, no reference...).
    Tolerance timers freeze on UNKNOWN instead of counting or resetting.
    """

    TRUE = "TRUE"
    FALSE = "FALSE"
    UNKNOWN = "UNKNOWN"

    @staticmethod
    def of(value: bool | None) -> Tri:
        if value is None:
            return Tri.UNKNOWN
        return Tri.TRUE if value else Tri.FALSE

    def __invert__(self) -> Tri:
        if self is Tri.UNKNOWN:
            return Tri.UNKNOWN
        return Tri.FALSE if self is Tri.TRUE else Tri.TRUE


class SessionMode(StrEnum):
    OFFICIAL_PHOTO = "OFFICIAL_PHOTO"
    """Verify against the official registry photo (default, ADR-0010)."""
    ENROLLMENT_ONLY = "ENROLLMENT_ONLY"
    """No official photo: only build a session template (fallback, ADR-0010)."""


class SessionState(StrEnum):
    CREATED = "CREATED"
    VERIFYING = "VERIFYING"
    VERIFICATION_FAILED = "VERIFICATION_FAILED"
    VERIFIED = "VERIFIED"
    MONITORING = "MONITORING"
    ENDED = "ENDED"


class ViolationCode(StrEnum):
    USER_MISSING = "USER_MISSING"
    MULTIPLE_FACES = "MULTIPLE_FACES"
    IDENTITY_MISMATCH = "IDENTITY_MISMATCH"
    SPOOFING_ATTEMPT = "SPOOFING_ATTEMPT"
    STREAM_INTERRUPTED = "STREAM_INTERRUPTED"


class WarningCode(StrEnum):
    LOW_LIGHT = "LOW_LIGHT"
    LOOKING_AWAY = "LOOKING_AWAY"


class Hint(StrEnum):
    """Guidance shown to the student. Never reveals detection details (e.g. spoofing)."""

    LOW_LIGHT = "LOW_LIGHT"
    NO_FACE = "NO_FACE"
    MULTIPLE_FACES = "MULTIPLE_FACES"
    FACE_TOO_SMALL = "FACE_TOO_SMALL"
    LOOK_AT_CAMERA = "LOOK_AT_CAMERA"
    HOLD_STILL = "HOLD_STILL"
    MATCHING = "MATCHING"
    VERIFIED = "VERIFIED"
    VERIFICATION_FAILED = "VERIFICATION_FAILED"
    WAITING = "WAITING"
    MONITORING = "MONITORING"


class VerificationStatus(StrEnum):
    VERIFIED = "VERIFIED"
    """Live face matched the official photo."""
    ENROLLED = "ENROLLED"
    """Only a session template was built; identity was not checked against a record."""
    FAILED = "FAILED"


class FailureReason(StrEnum):
    TIMEOUT_NO_MATCH = "TIMEOUT_NO_MATCH"
    TIMEOUT_NO_FACE = "TIMEOUT_NO_FACE"
    TIMEOUT_LOW_LIGHT = "TIMEOUT_LOW_LIGHT"
    LIVENESS_FAILED = "LIVENESS_FAILED"


@dataclass(frozen=True, slots=True)
class FrameAnalysis:
    """What the domain needs to know about one analysed frame.

    Attributes:
        timestamp: server receive time of the frame, monotonic seconds (ADR-0007).
        brightness: mean luminance of the frame, 0-255.
        lit: brightness is above the configured minimum.
        face_count: number of faces detected.
        face_quality_ok: the primary face is large, sharp and frontal enough to judge.
        face_too_small: the primary face is smaller than the minimum size.
        identity: TRUE if some face matches the reference, FALSE if none does,
            UNKNOWN if it cannot be judged (no face, poor quality, no reference).
        confidence: best calibrated match confidence in [0, 1], if computed.
        spoof: TRUE if the matched (or primary) face looks like a presentation attack.
        looking_away: TRUE if the primary face is turned clearly away from the screen.
    """

    timestamp: float
    brightness: float
    lit: bool
    face_count: int
    face_quality_ok: bool = False
    face_too_small: bool = False
    identity: Tri = Tri.UNKNOWN
    confidence: float | None = None
    spoof: Tri = Tri.UNKNOWN
    looking_away: Tri = Tri.UNKNOWN


# --------------------------------------------------------------------------- events


@dataclass(frozen=True, slots=True)
class ViolationStarted:
    code: ViolationCode
    since: float
    """When the condition began (monotonic seconds)."""
    at: float
    """When the tolerance was exceeded and the violation was raised."""
    tolerance_s: float
    details: dict[str, float | int | str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ViolationEnded:
    code: ViolationCode
    since: float
    at: float

    @property
    def duration_s(self) -> float:
        return max(0.0, self.at - self.since)


@dataclass(frozen=True, slots=True)
class WarningChanged:
    code: WarningCode
    active: bool
    at: float
    details: dict[str, float | int | str] = field(default_factory=dict)


DomainEvent = ViolationStarted | ViolationEnded | WarningChanged

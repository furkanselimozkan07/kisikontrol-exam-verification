"""Phase 2 - real-time monitoring rules (FR-MON-03 ... FR-MON-10).

The engine turns a stream of :class:`FrameAnalysis` objects (plus periodic ticks) into
violation and warning events. It knows nothing about cameras, models or networks.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from kisikontrol.domain.models import (
    DomainEvent,
    FrameAnalysis,
    Tri,
    ViolationCode,
    ViolationEnded,
    ViolationStarted,
    WarningChanged,
    WarningCode,
)
from kisikontrol.domain.tolerance import PersistenceTimer


@dataclass(frozen=True, slots=True)
class RuleSettings:
    tolerance_s: float
    clear_after_s: float = 1.0
    min_frames: int = 1
    enabled: bool = True


def _default_violation_rules() -> dict[ViolationCode, RuleSettings]:
    return {
        ViolationCode.USER_MISSING: RuleSettings(3.0),
        ViolationCode.MULTIPLE_FACES: RuleSettings(2.0),
        ViolationCode.IDENTITY_MISMATCH: RuleSettings(0.5, min_frames=2),
        ViolationCode.SPOOFING_ATTEMPT: RuleSettings(5.0, clear_after_s=1.5),
        ViolationCode.STREAM_INTERRUPTED: RuleSettings(5.0),
    }


def _default_warning_rules() -> dict[WarningCode, RuleSettings]:
    return {
        WarningCode.LOW_LIGHT: RuleSettings(5.0, clear_after_s=2.0),
        WarningCode.LOOKING_AWAY: RuleSettings(5.0, clear_after_s=1.0),
    }


@dataclass(frozen=True, slots=True)
class MonitoringPolicy:
    violations: Mapping[ViolationCode, RuleSettings] = field(
        default_factory=_default_violation_rules
    )
    warnings: Mapping[WarningCode, RuleSettings] = field(default_factory=_default_warning_rules)
    max_frame_gap_s: float = 1.5


# Each rule maps a frame to TRUE (condition present), FALSE (absent) or UNKNOWN.
Condition = Callable[[FrameAnalysis], Tri]


def user_missing(a: FrameAnalysis) -> Tri:
    if a.face_count > 0:
        return Tri.FALSE
    # No face in a very dark frame may just mean "cannot see": LOW_LIGHT covers that case.
    return Tri.TRUE if a.lit else Tri.UNKNOWN


def multiple_faces(a: FrameAnalysis) -> Tri:
    if a.face_count >= 2:
        return Tri.TRUE
    if a.face_count == 1:
        return Tri.FALSE
    return Tri.FALSE if a.lit else Tri.UNKNOWN


def identity_mismatch(a: FrameAnalysis) -> Tri:
    if a.face_count == 0:
        return Tri.FALSE  # nobody to mismatch; USER_MISSING handles absence
    return ~a.identity  # identity TRUE -> no mismatch; UNKNOWN stays UNKNOWN


def spoofing_attempt(a: FrameAnalysis) -> Tri:
    return a.spoof


def low_light(a: FrameAnalysis) -> Tri:
    return Tri.of(not a.lit)


def looking_away(a: FrameAnalysis) -> Tri:
    return a.looking_away if a.face_count > 0 else Tri.UNKNOWN


FRAME_RULES: dict[ViolationCode, Condition] = {
    ViolationCode.USER_MISSING: user_missing,
    ViolationCode.MULTIPLE_FACES: multiple_faces,
    ViolationCode.IDENTITY_MISMATCH: identity_mismatch,
    ViolationCode.SPOOFING_ATTEMPT: spoofing_attempt,
}

WARNING_RULES: dict[WarningCode, Condition] = {
    WarningCode.LOW_LIGHT: low_light,
    WarningCode.LOOKING_AWAY: looking_away,
}


def _details(code: ViolationCode, a: FrameAnalysis) -> dict[str, float | int | str]:
    if code is ViolationCode.MULTIPLE_FACES:
        return {"face_count": a.face_count}
    if code is ViolationCode.IDENTITY_MISMATCH and a.confidence is not None:
        return {"confidence": round(a.confidence, 3)}
    return {}


class MonitoringRuleEngine:
    """Evaluates the monitoring rules for one exam session."""

    def __init__(self, policy: MonitoringPolicy, started_at: float) -> None:
        self.policy = policy
        self._timers: dict[ViolationCode, PersistenceTimer] = {}
        for code in FRAME_RULES:
            rule = policy.violations[code]
            if rule.enabled:
                self._timers[code] = PersistenceTimer(
                    rule.tolerance_s,
                    clear_after_s=rule.clear_after_s,
                    min_frames=rule.min_frames,
                    max_gap_s=policy.max_frame_gap_s,
                )
        self._warning_timers: dict[WarningCode, PersistenceTimer] = {}
        for wcode, wrule in policy.warnings.items():
            if wrule.enabled:
                self._warning_timers[wcode] = PersistenceTimer(
                    wrule.tolerance_s,
                    clear_after_s=wrule.clear_after_s,
                    min_frames=wrule.min_frames,
                    max_gap_s=policy.max_frame_gap_s,
                )
        stream_rule = policy.violations[ViolationCode.STREAM_INTERRUPTED]
        self._stream_enabled = stream_rule.enabled
        self._stream_tolerance = stream_rule.tolerance_s
        self._last_frame_at = started_at
        self._stream_active_since: float | None = None

    # ----------------------------------------------------------------- queries
    @property
    def active_violations(self) -> list[ViolationCode]:
        active = [code for code, timer in self._timers.items() if timer.active]
        if self._stream_active_since is not None:
            active.append(ViolationCode.STREAM_INTERRUPTED)
        return active

    @property
    def active_warnings(self) -> list[WarningCode]:
        return [code for code, timer in self._warning_timers.items() if timer.active]

    # ----------------------------------------------------------------- inputs
    def on_frame(self, a: FrameAnalysis) -> list[DomainEvent]:
        events: list[DomainEvent] = []
        if self._stream_active_since is not None:
            events.append(
                ViolationEnded(
                    ViolationCode.STREAM_INTERRUPTED, self._stream_active_since, a.timestamp
                )
            )
            self._stream_active_since = None
        self._last_frame_at = max(self._last_frame_at, a.timestamp)

        for code, timer in self._timers.items():
            transition = timer.update(FRAME_RULES[code](a), a.timestamp)
            if transition is None:
                continue
            if transition.kind == "started":
                events.append(
                    ViolationStarted(
                        code,
                        transition.since,
                        transition.at,
                        timer.tolerance_s,
                        _details(code, a),
                    )
                )
            else:
                events.append(ViolationEnded(code, transition.since, transition.at))

        for wcode, wtimer in self._warning_timers.items():
            transition = wtimer.update(WARNING_RULES[wcode](a), a.timestamp)
            if transition is None:
                continue
            details: dict[str, float | int | str] = {}
            if wcode is WarningCode.LOW_LIGHT:
                details = {"brightness": round(a.brightness, 1)}
            events.append(WarningChanged(wcode, transition.kind == "started", a.timestamp, details))
        return events

    def on_tick(self, now: float) -> list[DomainEvent]:
        """Detect a silent stream (FR-MON-07). Call periodically, e.g. every 250 ms."""
        if not self._stream_enabled or self._stream_active_since is not None:
            return []
        if now - self._last_frame_at >= self._stream_tolerance:
            self._stream_active_since = self._last_frame_at
            return [
                ViolationStarted(
                    ViolationCode.STREAM_INTERRUPTED,
                    self._last_frame_at,
                    now,
                    self._stream_tolerance,
                )
            ]
        return []

    def stop(self, now: float) -> list[DomainEvent]:
        """End every active violation and warning (monitoring paused or session ended)."""
        events: list[DomainEvent] = []
        for code, timer in self._timers.items():
            transition = timer.force_end(now)
            if transition is not None:
                events.append(ViolationEnded(code, transition.since, transition.at))
        if self._stream_active_since is not None:
            events.append(
                ViolationEnded(ViolationCode.STREAM_INTERRUPTED, self._stream_active_since, now)
            )
            self._stream_active_since = None
        for wcode, wtimer in self._warning_timers.items():
            if wtimer.force_end(now) is not None:
                events.append(WarningChanged(wcode, False, now))
        return events

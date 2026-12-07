"""MonitoringRuleEngine - FR-MON-03..10."""

from __future__ import annotations

import pytest

from kisikontrol.domain.models import (
    FrameAnalysis,
    Tri,
    ViolationCode,
    ViolationEnded,
    ViolationStarted,
    WarningChanged,
    WarningCode,
)
from kisikontrol.domain.rules import MonitoringPolicy, MonitoringRuleEngine

V = ViolationCode


def frame(t: float, **kw) -> FrameAnalysis:
    base = {
        "brightness": 120.0,
        "lit": True,
        "face_count": 1,
        "face_quality_ok": True,
        "identity": Tri.TRUE,
        "confidence": 0.95,
        "spoof": Tri.FALSE,
        "looking_away": Tri.FALSE,
    }
    base.update(kw)
    return FrameAnalysis(timestamp=t, **base)


def run(engine: MonitoringRuleEngine, frames: list[FrameAnalysis]):
    events = []
    for f in frames:
        events.extend(engine.on_frame(f))
    return events


def started(events, code):
    return [e for e in events if isinstance(e, ViolationStarted) and e.code is code]


def ended(events, code):
    return [e for e in events if isinstance(e, ViolationEnded) and e.code is code]


@pytest.fixture
def engine():
    return MonitoringRuleEngine(MonitoringPolicy(), started_at=0.0)


def test_clean_session_produces_no_events(engine):
    assert run(engine, [frame(i * 0.5) for i in range(240)]) == []


def test_user_missing_after_three_seconds(engine):
    events = run(engine, [frame(i * 0.5, face_count=0, identity=Tri.UNKNOWN) for i in range(8)])
    s = started(events, V.USER_MISSING)
    assert len(s) == 1
    assert s[0].at == pytest.approx(3.0)
    assert s[0].tolerance_s == 3.0


def test_user_missing_not_raised_in_the_dark(engine):
    dark = [frame(i * 0.5, face_count=0, lit=False, brightness=10) for i in range(20)]
    events = run(engine, dark)
    assert started(events, V.USER_MISSING) == []
    # ...but darkness itself is reported as a warning (FR-MON-10)
    warnings = [e for e in events if isinstance(e, WarningChanged)]
    assert warnings[0].code is WarningCode.LOW_LIGHT
    assert warnings[0].active


def test_multiple_faces_after_two_seconds_with_details(engine):
    events = run(engine, [frame(i * 0.5, face_count=2) for i in range(6)])
    s = started(events, V.MULTIPLE_FACES)
    assert len(s) == 1
    assert s[0].at == pytest.approx(2.0)
    assert s[0].details == {"face_count": 2}


def test_someone_walking_past_for_one_second_is_ignored(engine):
    frames = [frame(i * 0.5) for i in range(4)]
    frames += [frame(2 + i * 0.5, face_count=2) for i in range(2)]
    frames += [frame(3 + i * 0.5) for i in range(6)]
    assert started(run(engine, frames), V.MULTIPLE_FACES) == []


def test_identity_mismatch_needs_two_frames(engine):
    events = run(engine, [frame(0.0, identity=Tri.FALSE, confidence=0.2)])
    assert started(events, V.IDENTITY_MISMATCH) == []
    events = run(engine, [frame(0.5, identity=Tri.FALSE, confidence=0.2)])
    s = started(events, V.IDENTITY_MISMATCH)
    assert len(s) == 1
    assert s[0].details == {"confidence": 0.2}


def test_blurry_frames_never_cause_identity_mismatch(engine):
    frames = [frame(i * 0.5, identity=Tri.UNKNOWN, face_quality_ok=False) for i in range(40)]
    assert started(run(engine, frames), V.IDENTITY_MISMATCH) == []


def test_spoofing_after_five_seconds(engine):
    events = run(engine, [frame(i * 0.5, spoof=Tri.TRUE) for i in range(11)])
    s = started(events, V.SPOOFING_ATTEMPT)
    assert len(s) == 1
    assert s[0].at == pytest.approx(5.0)


def test_spoofing_survives_an_occasional_live_frame(engine):
    """Texture models are noisy: one 'live' frame inside a photo attack must not reset."""
    conds = [Tri.TRUE] * 6 + [Tri.FALSE] + [Tri.TRUE] * 6
    events = run(engine, [frame(i * 0.5, spoof=c) for i, c in enumerate(conds)])
    assert len(started(events, V.SPOOFING_ATTEMPT)) == 1


def test_looking_away_warning(engine):
    events = run(engine, [frame(i * 0.5, looking_away=Tri.TRUE) for i in range(12)])
    w = [e for e in events if isinstance(e, WarningChanged)]
    assert [(e.code, e.active) for e in w] == [(WarningCode.LOOKING_AWAY, True)]


def test_stream_interrupted_via_ticks_and_ended_by_next_frame(engine):
    run(engine, [frame(0.0)])
    assert engine.on_tick(4.0) == []
    ev = engine.on_tick(5.0)
    assert len(ev) == 1
    assert isinstance(ev[0], ViolationStarted)
    assert ev[0].code is V.STREAM_INTERRUPTED
    assert ev[0].since == 0.0
    assert engine.on_tick(6.0) == []  # reported once
    assert V.STREAM_INTERRUPTED in engine.active_violations
    events = engine.on_frame(frame(9.0))
    e = ended(events, V.STREAM_INTERRUPTED)
    assert len(e) == 1
    assert e[0].duration_s == pytest.approx(9.0)
    assert V.STREAM_INTERRUPTED not in engine.active_violations


def test_stop_ends_everything(engine):
    run(engine, [frame(i * 0.5, face_count=0, identity=Tri.UNKNOWN) for i in range(8)])
    engine.on_tick(20.0)
    assert set(engine.active_violations) == {V.USER_MISSING, V.STREAM_INTERRUPTED}
    events = engine.stop(21.0)
    assert {e.code for e in events if isinstance(e, ViolationEnded)} == {
        V.USER_MISSING,
        V.STREAM_INTERRUPTED,
    }
    assert engine.active_violations == []


def test_disabled_rule_is_ignored():
    from kisikontrol.domain.rules import RuleSettings

    policy = MonitoringPolicy(
        violations={**MonitoringPolicy().violations, V.USER_MISSING: RuleSettings(3, enabled=False)}
    )
    engine = MonitoringRuleEngine(policy, 0.0)
    events = run(engine, [frame(i * 0.5, face_count=0) for i in range(20)])
    assert started(events, V.USER_MISSING) == []

"""PersistenceTimer - ADR-0007, FR-MON-03..07."""

from __future__ import annotations

import itertools

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from kisikontrol.domain.models import Tri
from kisikontrol.domain.tolerance import PersistenceTimer

T, F, U = Tri.TRUE, Tri.FALSE, Tri.UNKNOWN
FPS2 = 0.5  # seconds between frames at 2 FPS


def feed(timer: PersistenceTimer, conds: list[Tri], step: float = FPS2, start: float = 0.0):
    out = []
    for i, c in enumerate(conds):
        tr = timer.update(c, start + i * step)
        if tr is not None:
            out.append((i, tr))
    return out


def test_starts_exactly_when_tolerance_is_reached():
    timer = PersistenceTimer(3.0)
    events = feed(timer, [T] * 7)  # t = 0.0 .. 3.0
    assert len(events) == 1
    i, tr = events[0]
    assert tr.kind == "started"
    assert i == 6  # third second
    assert tr.since == 0.0
    assert tr.at == pytest.approx(3.0)


def test_pencil_drop_shorter_than_tolerance_raises_nothing():
    """FR-MON-03: absent for 2.5 s, then back -> no USER_MISSING."""
    timer = PersistenceTimer(3.0)
    assert feed(timer, [T] * 6 + [F] * 6) == []


def test_reports_a_long_absence_once_and_ends_with_its_duration():
    timer = PersistenceTimer(3.0, clear_after_s=1.0)
    events = feed(timer, [T] * 21 + [F] * 4)  # absent t=0..10, back at 10.5
    kinds = [tr.kind for _, tr in events]
    assert kinds == ["started", "ended"]
    ended = events[1][1]
    assert ended.since == 0.0
    assert ended.at == pytest.approx(10.5)
    assert ended.duration_s == pytest.approx(10.5)


def test_single_good_frame_does_not_end_an_active_violation():
    """Hysteresis: one FALSE frame inside clear_after_s is ignored."""
    timer = PersistenceTimer(1.0, clear_after_s=1.0)
    events = feed(timer, [T] * 4 + [F] + [T] * 4)
    assert [tr.kind for _, tr in events] == ["started"]
    assert timer.active


def test_unknown_freezes_the_timer_without_resetting_it():
    timer = PersistenceTimer(3.0)
    # 2 s of TRUE, 5 s of UNKNOWN, then TRUE again. The UNKNOWN interval (and the step
    # out of it) is not counted, so 2 more TRUE frames bring the run only to 2.5 s.
    conds = [T] * 5 + [U] * 10 + [T] * 2
    events = feed(timer, conds)
    assert events == []
    assert timer.elapsed_s == pytest.approx(2.5)
    tr = timer.update(T, len(conds) * FPS2)
    assert tr is not None
    assert tr.kind == "started"
    assert timer.elapsed_s == pytest.approx(3.0)


def test_unknown_alone_never_starts_anything():
    timer = PersistenceTimer(0.0)
    assert feed(timer, [U] * 50) == []


def test_frame_gap_longer_than_max_gap_is_not_counted():
    timer = PersistenceTimer(3.0, max_gap_s=1.5)
    assert timer.update(T, 0.0) is None
    assert timer.update(T, 5.0) is None  # 5 s gap: the server was stalled, not counted
    assert timer.elapsed_s == 0.0


def test_zero_tolerance_with_min_frames_needs_two_frames():
    timer = PersistenceTimer(0.0, min_frames=2)
    assert timer.update(T, 0.0) is None
    tr = timer.update(T, 0.5)
    assert tr is not None
    assert tr.kind == "started"


def test_zero_tolerance_single_frame():
    timer = PersistenceTimer(0.0, min_frames=1)
    tr = timer.update(T, 0.0)
    assert tr is not None
    assert tr.kind == "started"


def test_force_end_closes_an_active_run():
    timer = PersistenceTimer(1.0)
    feed(timer, [T] * 4)
    tr = timer.force_end(10.0)
    assert tr is not None
    assert tr.kind == "ended"
    assert tr.duration_s == pytest.approx(10.0)
    assert not timer.active


def test_force_end_on_inactive_run_is_silent():
    timer = PersistenceTimer(5.0)
    feed(timer, [T] * 2)
    assert timer.force_end(1.0) is None


def test_rejects_time_going_backwards():
    timer = PersistenceTimer(1.0)
    timer.update(T, 5.0)
    with pytest.raises(ValueError, match="non-decreasing"):
        timer.update(T, 4.0)


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [({"tolerance_s": -1}, "non-negative"), ({"tolerance_s": 1, "min_frames": 0}, "min_frames")],
)
def test_rejects_invalid_settings(kwargs, message):
    with pytest.raises(ValueError, match=message):
        PersistenceTimer(**kwargs)


@settings(max_examples=300, deadline=None)
@given(
    conds=st.lists(st.sampled_from([T, F, U]), max_size=80),
    tolerance=st.sampled_from([0.5, 2.0, 3.0, 5.0]),
)
def test_property_never_fires_without_enough_true_time(conds, tolerance):
    """Property: a violation starts only after >= tolerance seconds of TRUE time
    that is not interrupted by a clearing FALSE run."""
    timer = PersistenceTimer(tolerance, clear_after_s=1.0)
    true_time = 0.0
    prev = None
    for i, c in enumerate(conds):
        t = i * FPS2
        if c is T and prev is T:
            true_time += FPS2
        tr = timer.update(c, t)
        if tr is not None and tr.kind == "started":
            assert timer.elapsed_s >= tolerance
            assert true_time >= tolerance
        prev = c


@settings(max_examples=300, deadline=None)
@given(conds=st.lists(st.sampled_from([T, F, U]), max_size=80))
def test_property_starts_and_ends_alternate(conds):
    timer = PersistenceTimer(1.0, clear_after_s=0.5)
    kinds = [tr.kind for _, tr in feed(timer, conds)]
    for a, b in itertools.pairwise(kinds):
        assert a != b
    if kinds:
        assert kinds[0] == "started"

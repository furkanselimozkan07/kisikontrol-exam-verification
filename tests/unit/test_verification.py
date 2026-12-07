"""VerificationTracker - FR-VER-02..06, ADR-0010."""

from __future__ import annotations

import pytest

from kisikontrol.domain.models import (
    FailureReason,
    FrameAnalysis,
    Hint,
    Tri,
    VerificationStatus,
)
from kisikontrol.domain.verification import (
    Failed,
    Pending,
    Succeeded,
    VerificationKind,
    VerificationPolicy,
    VerificationTracker,
)


def good(t: float, **kw) -> FrameAnalysis:
    base = {
        "brightness": 120.0,
        "lit": True,
        "face_count": 1,
        "face_quality_ok": True,
        "identity": Tri.TRUE,
        "confidence": 0.9,
        "spoof": Tri.FALSE,
        "looking_away": Tri.FALSE,
    }
    base.update(kw)
    return FrameAnalysis(timestamp=t, **base)


def tracker(kind=VerificationKind.OFFICIAL_PHOTO, **policy):
    return VerificationTracker(VerificationPolicy(**policy), kind, started_at=0.0)


def test_three_consecutive_good_frames_verify():
    tr = tracker()
    assert tr.on_frame(good(0.0), 1) == Pending(Hint.MATCHING)
    assert tr.on_frame(good(0.5, confidence=0.8), 2) == Pending(Hint.MATCHING)
    out = tr.on_frame(good(1.0, confidence=1.0), 3)
    assert isinstance(out, Succeeded)
    assert out.status is VerificationStatus.VERIFIED
    assert out.confidence == pytest.approx(0.9)
    assert out.frame_ids == (1, 2, 3)
    assert tr.finished


def test_a_bad_frame_breaks_the_streak():
    tr = tracker()
    tr.on_frame(good(0.0), 1)
    tr.on_frame(good(0.5), 2)
    assert tr.on_frame(good(1.0, identity=Tri.FALSE), 3) == Pending(Hint.MATCHING)
    assert tr.progress == 0
    tr.on_frame(good(1.5), 4)
    tr.on_frame(good(2.0), 5)
    out = tr.on_frame(good(2.5), 6)
    assert isinstance(out, Succeeded)
    assert out.frame_ids == (4, 5, 6)


@pytest.mark.parametrize(
    ("kw", "hint"),
    [
        ({"lit": False}, Hint.LOW_LIGHT),
        ({"face_count": 0}, Hint.NO_FACE),
        ({"face_count": 2}, Hint.MULTIPLE_FACES),
        ({"face_too_small": True}, Hint.FACE_TOO_SMALL),
        ({"looking_away": Tri.TRUE}, Hint.LOOK_AT_CAMERA),
        ({"face_quality_ok": False}, Hint.HOLD_STILL),
        ({"spoof": Tri.TRUE}, Hint.HOLD_STILL),  # never reveals the spoof detection
        ({"spoof": Tri.UNKNOWN}, Hint.HOLD_STILL),
        ({"identity": Tri.FALSE}, Hint.MATCHING),
    ],
)
def test_hint_for_each_problem(kw, hint):
    assert tracker().on_frame(good(0.0, **kw), 1) == Pending(hint)


def test_low_light_has_priority_over_everything():
    out = tracker().on_frame(good(0.0, lit=False, face_count=0), 1)
    assert out == Pending(Hint.LOW_LIGHT)


def test_a_photo_cannot_verify():
    """S14: a face that matches but fails liveness never verifies."""
    tr = tracker(timeout_s=10)
    for i in range(19):
        assert isinstance(tr.on_frame(good(i * 0.5, spoof=Tri.TRUE), i), Pending)
    out = tr.on_frame(good(10.0, spoof=Tri.TRUE), 99)
    assert out == Failed(FailureReason.LIVENESS_FAILED, 0.9)


def test_liveness_can_be_disabled():
    tr = tracker(require_liveness=False, consecutive_frames=1)
    assert isinstance(tr.on_frame(good(0, spoof=Tri.UNKNOWN), 1), Succeeded)


def test_enrollment_ignores_identity_and_returns_enrolled():
    tr = tracker(VerificationKind.ENROLLMENT, consecutive_frames=2)
    tr.on_frame(good(0.0, identity=Tri.UNKNOWN, confidence=None), 1)
    out = tr.on_frame(good(0.5, identity=Tri.UNKNOWN, confidence=None), 2)
    assert isinstance(out, Succeeded)
    assert out.status is VerificationStatus.ENROLLED
    assert out.confidence is None


def test_reverification_returns_verified():
    tr = tracker(VerificationKind.REVERIFICATION, consecutive_frames=1)
    out = tr.on_frame(good(0.0), 1)
    assert isinstance(out, Succeeded)
    assert out.status is VerificationStatus.VERIFIED


@pytest.mark.parametrize(
    ("kw", "reason"),
    [
        ({"lit": False}, FailureReason.TIMEOUT_LOW_LIGHT),
        ({"face_count": 0}, FailureReason.TIMEOUT_NO_FACE),
        ({"identity": Tri.FALSE, "confidence": 0.3}, FailureReason.TIMEOUT_NO_MATCH),
    ],
)
def test_timeout_reason_follows_the_dominant_problem(kw, reason):
    tr = tracker(timeout_s=5)
    for i in range(10):
        tr.on_frame(good(i * 0.5, **kw), i)
    out = tr.on_tick(5.0)
    assert isinstance(out, Failed)
    assert out.reason is reason


def test_timeout_without_any_frame_means_no_face():
    tr = tracker(timeout_s=5)
    assert tr.on_tick(4.9) is None
    assert tr.on_tick(5.0) == Failed(FailureReason.TIMEOUT_NO_FACE, None)
    assert tr.on_tick(6.0) is None  # only once


def test_frame_after_finish_is_an_error():
    tr = tracker(consecutive_frames=1)
    tr.on_frame(good(0), 1)
    with pytest.raises(RuntimeError):
        tr.on_frame(good(1), 2)

"""State machine, temporal liveness and integrity score."""

from __future__ import annotations

import itertools
import random

import pytest

from kisikontrol.domain.liveness import (
    StaticSceneDetector,
    StaticSceneSettings,
    combine_spoof_signals,
)
from kisikontrol.domain.models import SessionState as S
from kisikontrol.domain.models import Tri, ViolationCode
from kisikontrol.domain.scoring import Episode, RiskLevel, risk_level, risk_score
from kisikontrol.domain.session import TRANSITIONS, InvalidTransitionError, SessionStateMachine

# ------------------------------------------------------------------ state machine

ALLOWED = [(src, dst) for src, targets in TRANSITIONS.items() for dst in targets]
FORBIDDEN = [(a, b) for a, b in itertools.product(S, S) if (a, b) not in ALLOWED]


@pytest.mark.parametrize(("src", "dst"), ALLOWED)
def test_allowed_transition(src, dst):
    sm = SessionStateMachine(src)
    assert sm.transition(dst) is src
    assert sm.state is dst


@pytest.mark.parametrize(("src", "dst"), FORBIDDEN)
def test_forbidden_transition(src, dst):
    sm = SessionStateMachine(src)
    with pytest.raises(InvalidTransitionError):
        sm.transition(dst)
    assert sm.state is src


def test_happy_path():
    sm = SessionStateMachine()
    for s in (S.VERIFYING, S.VERIFIED, S.MONITORING, S.VERIFYING, S.MONITORING, S.ENDED):
        sm.transition(s)
    assert sm.is_terminal


# ------------------------------------------------------------------ liveness

FACE = ((100.0, 100.0), (160.0, 100.0), (130.0, 130.0), (110.0, 160.0), (150.0, 160.0))


def shifted(dx: float, dy: float = 0.0):
    return tuple((x + dx, y + dy) for x, y in FACE)


def test_frozen_face_is_detected():
    det = StaticSceneDetector()
    results = [det.update(i * 0.5, FACE) for i in range(8)]
    assert results[0] is Tri.UNKNOWN
    assert results[-1] is Tri.TRUE


def test_living_face_moves():
    rng = random.Random(1)
    det = StaticSceneDetector()
    out = Tri.UNKNOWN
    for i in range(10):
        out = det.update(i * 0.5, shifted(rng.uniform(-1.5, 1.5), rng.uniform(-1.5, 1.5)))
    assert out is Tri.FALSE


def test_losing_the_face_resets_the_window():
    det = StaticSceneDetector(StaticSceneSettings(window_s=2, min_samples=3))
    for i in range(6):
        det.update(i * 0.5, FACE)
    assert det.update(3.0, None) is Tri.UNKNOWN
    assert det.update(3.5, FACE) is Tri.UNKNOWN


@pytest.mark.parametrize(
    ("texture", "frozen", "expected"),
    [
        (Tri.TRUE, Tri.FALSE, Tri.TRUE),
        (Tri.FALSE, Tri.TRUE, Tri.TRUE),
        (Tri.FALSE, Tri.FALSE, Tri.FALSE),
        (Tri.FALSE, Tri.UNKNOWN, Tri.UNKNOWN),
        (Tri.UNKNOWN, Tri.FALSE, Tri.UNKNOWN),
    ],
)
def test_combine_spoof_signals(texture, frozen, expected):
    assert combine_spoof_signals(texture, frozen) is expected


# ------------------------------------------------------------------ scoring


def test_clean_session_scores_zero():
    assert risk_score([]) == 0
    assert risk_level(0) is RiskLevel.LOW


def test_identity_mismatch_weighs_more_than_user_missing():
    a = risk_score([Episode(ViolationCode.IDENTITY_MISMATCH, 1)])
    b = risk_score([Episode(ViolationCode.USER_MISSING, 1)])
    assert a > b


def test_score_is_capped():
    eps = [Episode(ViolationCode.IDENTITY_MISMATCH, 600)] * 5
    assert risk_score(eps) == 100
    assert risk_level(100) is RiskLevel.HIGH


def test_medium_band():
    assert risk_level(20) is RiskLevel.MEDIUM
    assert risk_level(49) is RiskLevel.MEDIUM


def test_tri_helpers():
    assert Tri.of(None) is Tri.UNKNOWN
    assert ~Tri.TRUE is Tri.FALSE
    assert ~Tri.UNKNOWN is Tri.UNKNOWN

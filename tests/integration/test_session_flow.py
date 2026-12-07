"""End-to-end through the real WebSocket API with scripted models and a manual clock."""

from __future__ import annotations

import pytest
from starlette.websockets import WebSocketDisconnect

from support.harness import Channel, Harness, Student, create

pytestmark = pytest.mark.timeout(60)


@pytest.fixture
def h():
    with Harness() as harness:
        yield harness


VERIFY_FRAMES = 9
"""Enough for the 3 s liveness window to fill (5 frames) plus 3 consecutive good frames."""


def verify(h: Harness, ctl: Channel, student: Student, **kw) -> None:
    student.frames(VERIFY_FRAMES, **kw)
    ctl.expect("verification.result", status="VERIFIED")
    ctl.expect("state.changed", current="VERIFIED")


def test_happy_path_verify_monitor_violation_and_report(h):
    with h.control() as cws, h.stream() as sws:
        ctl = Channel(cws)
        created = create(ctl)
        sid = created["session_id"]
        assert created["seq"] == 1
        assert created["payload"]["stream_token"].startswith("kk_st_")
        assert created["payload"]["stream_url"].endswith("/v1/stream")
        ctl.expect("state.changed", current="CREATED")

        student = Student(h, sws)
        ready = student.hello(created["payload"]["stream_token"])
        assert ready["payload"]["target_fps"] == 2.0
        ctl.expect("stream.status", connected=True)
        ctl.expect("state.changed", current="VERIFYING", reason="STREAM_CONNECTED")

        verify(h, ctl, student)
        student.ch.expect("hint", code="VERIFIED")

        ctl.send("monitoring.start", session_id=sid)
        ctl.expect("ack")
        ctl.expect("state.changed", current="MONITORING")

        student.frames(10)  # 5 s of normal exam work
        student.frames(9, faces=0)  # leaves for 4.5 s
        started = ctl.expect("violation.started", code="USER_MISSING")
        assert started["payload"]["tolerance_s"] == 3.0
        student.frames(3)
        ended = ctl.expect("violation.ended", code="USER_MISSING")
        assert ended["payload"]["violation_id"] == started["payload"]["violation_id"]
        assert ended["payload"]["duration_s"] == pytest.approx(4.5)

        ctl.send("session.end", {"reason": "EXAM_FINISHED"}, session_id=sid)
        ctl.expect("state.changed", current="ENDED")
        report = ctl.expect("session.report")["payload"]
        assert report["verification"]["status"] == "VERIFIED"
        assert [v["code"] for v in report["violations"]] == ["USER_MISSING"]
        assert report["risk_score"] > 0
        assert report["monitored_s"] > 0
        student.ch.expect("stream.closed", reason="SESSION_ENDED")

        seqs = [m["seq"] for m in ctl.log if m["session_id"] == sid and m["seq"] is not None]
        assert seqs == sorted(seqs)
        assert len(seqs) == len(set(seqs))


def test_pencil_drop_does_not_raise_user_missing(h):
    with h.control() as cws, h.stream() as sws:
        ctl = Channel(cws)
        created = create(ctl)
        student = Student(h, sws)
        student.hello(created["payload"]["stream_token"])
        verify(h, ctl, student)
        ctl.send("monitoring.start", session_id=created["session_id"])
        ctl.expect("state.changed", current="MONITORING")
        student.frames(4)
        student.frames(5, faces=0)  # 2.5 s away
        student.frames(6)
        ctl.send("ping")
        ctl.expect("pong")
        assert "violation.started" not in ctl.types()


@pytest.mark.parametrize(
    ("scene", "code", "frames"),
    [
        ({"faces": 2}, "MULTIPLE_FACES", 6),
        ({"who": "B"}, "IDENTITY_MISMATCH", 3),
        ({"spoof": 0.95}, "SPOOFING_ATTEMPT", 12),
        # frozen image: 3 s analysis window + 5 s tolerance
        ({"still": True}, "SPOOFING_ATTEMPT", 20),
    ],
)
def test_each_violation_is_raised(h, scene, code, frames):
    with h.control() as cws, h.stream() as sws:
        ctl = Channel(cws)
        created = create(ctl)
        student = Student(h, sws)
        student.hello(created["payload"]["stream_token"])
        verify(h, ctl, student)
        ctl.send("monitoring.start", session_id=created["session_id"])
        ctl.expect("state.changed", current="MONITORING")
        student.frames(2)
        student.frames(frames, **scene)
        ctl.expect("violation.started", code=code)


def test_dark_room_during_verification_warns_e_sinav_and_student(h):
    with h.control() as cws, h.stream() as sws:
        ctl = Channel(cws)
        created = create(ctl)
        student = Student(h, sws)
        student.hello(created["payload"]["stream_token"])
        student.frames(2, brightness=20)
        ctl.expect("warning", code="LOW_LIGHT", active=True)
        student.ch.expect("hint", code="LOW_LIGHT")
        verify(h, ctl, student)
        ctl.expect("warning", code="LOW_LIGHT", active=False)


def test_a_photo_cannot_pass_verification(h):
    with h.control() as cws, h.stream() as sws:
        ctl = Channel(cws)
        created = create(ctl)
        student = Student(h, sws)
        student.hello(created["payload"]["stream_token"])
        student.frames(20, spoof=0.97)
        h.clock.advance(60)
        h.tick()
        result = ctl.expect("verification.result", status="FAILED")
        assert result["payload"]["reason"] == "LIVENESS_FAILED"
        ctl.expect("state.changed", current="VERIFICATION_FAILED")
        student.ch.expect("hint", code="VERIFICATION_FAILED")

        # The proctor lets the student try again (after removing the photo).
        ctl.send("verification.retry", session_id=created["session_id"])
        ctl.expect("state.changed", current="VERIFYING", reason="RETRY")
        verify(h, ctl, student)


def test_wrong_person_cannot_verify(h):
    with h.control() as cws, h.stream() as sws:
        ctl = Channel(cws)
        created = create(ctl)
        student = Student(h, sws)
        student.hello(created["payload"]["stream_token"])
        student.frames(12, who="B")
        h.clock.advance(60)
        h.tick()
        result = ctl.expect("verification.result", status="FAILED")
        assert result["payload"]["reason"] == "TIMEOUT_NO_MATCH"
        assert result["payload"]["confidence"] < 0.5


def test_enrollment_only_mode(h):
    with h.control() as cws, h.stream() as sws:
        ctl = Channel(cws)
        created = create(ctl, mode="ENROLLMENT_ONLY")
        student = Student(h, sws)
        student.hello(created["payload"]["stream_token"])
        student.frames(VERIFY_FRAMES, who="C")
        ctl.expect("verification.result", status="ENROLLED")
        ctl.send("monitoring.start", session_id=created["session_id"])
        ctl.expect("state.changed", current="MONITORING")
        # The template is now person C: someone else is a mismatch.
        student.frames(3, who="A")
        ctl.expect("violation.started", code="IDENTITY_MISMATCH")


def test_stream_interruption_and_reverification(h):
    with h.control() as cws:
        ctl = Channel(cws)
        created = create(ctl)
        token = created["payload"]["stream_token"]
        with h.stream() as sws:
            student = Student(h, sws)
            student.hello(token)
            verify(h, ctl, student)
            ctl.send("monitoring.start", session_id=created["session_id"])
            ctl.expect("state.changed", current="MONITORING")
            student.frames(4)
        ctl.expect("stream.status", connected=False)
        h.clock.advance(6)
        h.tick()
        ctl.expect("violation.started", code="STREAM_INTERRUPTED")

        with h.stream() as sws2:  # page reload / Wi-Fi back: same token
            student = Student(h, sws2)
            student.hello(token)
            ended = ctl.expect("violation.ended", code="STREAM_INTERRUPTED")
            assert ended["payload"]["duration_s"] >= 5
            ctl.expect("state.changed", current="VERIFYING", reason="STREAM_RECONNECTED")
            student.frames(VERIFY_FRAMES)
            result = ctl.expect("verification.result", status="VERIFIED")
            assert result["payload"]["reverification"] is True
            ctl.expect("state.changed", current="MONITORING", reason="REVERIFIED")


def test_new_stream_connection_replaces_the_old_one(h):
    with h.control() as cws:
        ctl = Channel(cws)
        token = create(ctl)["payload"]["stream_token"]
        with h.stream() as first, h.stream() as second:
            a, b = Student(h, first), Student(h, second)
            a.hello(token)
            b.hello(token)
            a.ch.expect("stream.closed", reason="REPLACED_BY_NEW_CONNECTION")


def test_unused_session_expires(h):
    with h.control() as cws:
        ctl = Channel(cws)
        created = create(ctl)
        h.clock.advance(h.settings.limits.stream_token_ttl_s + 1)
        h.tick()
        ctl.expect("state.changed", current="ENDED", reason="IDLE_TIMEOUT")
        with h.stream() as sws:
            s = Channel(sws)
            s.send("stream.hello", {"stream_token": created["payload"]["stream_token"]})
            assert s.expect("error")["payload"]["code"] == "INVALID_TOKEN"


def test_status_heartbeat_includes_risk(h):
    with h.control() as cws, h.stream() as sws:
        ctl = Channel(cws)
        created = create(ctl)
        Student(h, sws).hello(created["payload"]["stream_token"])
        h.clock.advance(6)
        h.tick()
        status = ctl.expect("session.status")["payload"]
        assert status["state"] == "VERIFYING"
        assert status["stream_connected"] is True
        assert status["risk_level"] == "LOW"


def test_one_session_failure_does_not_affect_another(h):
    with h.control() as cws, h.stream() as s1, h.stream() as s2:
        ctl = Channel(cws)
        c1 = create(ctl, candidate="S1")
        c2 = create(ctl, candidate="S2")
        a, b = Student(h, s1), Student(h, s2)
        a.hello(c1["payload"]["stream_token"])
        b.hello(c2["payload"]["stream_token"])
        a.ch.ws.send_bytes(b"\xff\xd8 broken jpeg")
        assert a.ch.expect("error")["payload"]["code"] == "FRAME_REJECTED"
        verify(h, ctl, b)


def test_invalid_stream_hello_closes_the_socket(h):
    with h.stream() as sws:
        s = Channel(sws)
        s.send("stream.hello", {"stream_token": "kk_st_not-a-real-token"})
        assert s.expect("error")["payload"]["code"] == "INVALID_TOKEN"
        with pytest.raises(WebSocketDisconnect):
            sws.receive_text()

"""Authentication, validation, limits, resume, privacy - NFR-SEC, FR-SES."""

from __future__ import annotations

import base64
import json

import pytest
from starlette.websockets import WebSocketDisconnect

from support.harness import API_KEY, Channel, Harness, Student, create, msg, reference
from support.scripted import scene

pytestmark = pytest.mark.timeout(60)


@pytest.fixture
def h():
    with Harness() as harness:
        yield harness


@pytest.mark.parametrize("key", [None, "wrong-key"])
def test_control_requires_the_api_key(h, key):
    with pytest.raises(WebSocketDisconnect) as exc, h.control(key=key) as ws:
        ws.receive_text()
    assert exc.value.code == 4401


def test_stream_rejects_foreign_origins(h):
    with pytest.raises(WebSocketDisconnect) as exc, h.stream(origin="https://evil.example") as ws:
        ws.receive_text()
    assert exc.value.code == 4403


def test_server_refuses_to_start_without_api_key():
    from kisikontrol.infra.config import load_settings
    from kisikontrol.main import ConfigurationError, create_app

    with pytest.raises(ConfigurationError):
        create_app(load_settings(None, {}))


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        ("not json", "INVALID_MESSAGE"),
        ("[1,2]", "INVALID_MESSAGE"),
        (json.dumps({**msg("ping"), "v": 2}), "UNSUPPORTED_VERSION"),
        (json.dumps(msg("no.such.type")), "INVALID_MESSAGE"),
        (json.dumps(msg("session.create", {"exam_id": ""})), "INVALID_MESSAGE"),
        (json.dumps(msg("monitoring.start", session_id="nope")), "UNKNOWN_SESSION"),
    ],
)
def test_bad_control_messages_get_errors_and_keep_the_connection(h, raw, code):
    with h.control() as ws:
        ctl = Channel(ws)
        ws.send_text(raw)
        assert ctl.expect("error")["payload"]["code"] == code
        ctl.send("ping")
        ctl.expect("pong")


def test_command_in_wrong_state(h):
    with h.control() as ws:
        ctl = Channel(ws)
        sid = create(ctl)["session_id"]
        ctl.send("monitoring.start", session_id=sid)
        err = ctl.expect("error")["payload"]
        assert err["code"] == "INVALID_STATE"


@pytest.mark.parametrize(
    ("ref", "subcode"),
    [
        ({"faces": 0}, "NO_FACE"),
        ({"faces": 2}, "MULTIPLE_FACES"),
        ({"width": 30}, "LOW_QUALITY"),
        ({"sharpness": 1}, "LOW_QUALITY"),
    ],
)
def test_invalid_reference_photo(h, ref, subcode):
    with h.control() as ws:
        ctl = Channel(ws)
        ctl.send(
            "session.create",
            {"exam_id": "E", "candidate_id": "S", "reference_image": reference(**ref)},
        )
        err = ctl.expect("error")["payload"]
        assert (err["code"], err["subcode"]) == ("REFERENCE_INVALID", subcode)


def test_reference_must_be_base64_and_present(h):
    with h.control() as ws:
        ctl = Channel(ws)
        ctl.send(
            "session.create",
            {
                "exam_id": "E",
                "candidate_id": "S",
                "reference_image": {"format": "jpeg", "data_base64": "@@@"},
            },
        )
        assert ctl.expect("error")["payload"]["subcode"] == "DECODE_ERROR"
        ctl.send("session.create", {"exam_id": "E", "candidate_id": "S"})
        assert ctl.expect("error")["payload"]["code"] == "REFERENCE_INVALID"


def test_one_active_session_per_candidate(h):
    with h.control() as ws:
        ctl = Channel(ws)
        create(ctl, candidate="S1")
        ctl.send(
            "session.create",
            {"exam_id": "BIM453-FINAL", "candidate_id": "S1", "reference_image": reference()},
        )
        assert ctl.expect("error")["payload"]["code"] == "SESSION_ALREADY_ACTIVE"


def test_capacity_limit():
    with Harness(KISIKONTROL__LIMITS__MAX_SESSIONS="1") as h, h.control() as ws:
        ctl = Channel(ws)
        create(ctl, candidate="S1")
        ctl.send(
            "session.create",
            {"exam_id": "X", "candidate_id": "S2", "reference_image": reference()},
        )
        assert ctl.expect("error")["payload"]["code"] == "CAPACITY_EXCEEDED"


def test_resume_delivers_missed_events_in_order(h):
    with h.control() as ws1:
        ctl = Channel(ws1)
        created = create(ctl)
        sid = created["session_id"]
        last = created["seq"]
    # e-Sınav backend is offline while the student connects
    with h.stream() as sws:
        Student(h, sws).hello(created["payload"]["stream_token"])
        with h.control() as ws2:
            ctl2 = Channel(ws2)
            ctl2.send("control.resume", {"sessions": [{"session_id": sid, "last_seq": last}]})
            replayed = [ctl2.expect("state.changed", current="CREATED")]
            replayed.append(ctl2.expect("stream.status"))
            replayed.append(ctl2.expect("state.changed", current="VERIFYING"))
            seqs = [m["seq"] for m in replayed]
            assert seqs == [last + 1, last + 2, last + 3]


def test_resume_reports_lost_events():
    with Harness(KISIKONTROL__LIMITS__EVENT_BUFFER_PER_SESSION="2") as h, h.control() as ws:
        ctl = Channel(ws)
        created = create(ctl)
        with h.stream() as sws:
            Student(h, sws).hello(created["payload"]["stream_token"])
        ctl.send(
            "control.resume", {"sessions": [{"session_id": created["session_id"], "last_seq": 0}]}
        )
        err = ctl.expect("error", code="EVENTS_LOST")["payload"]
        assert err["details"]["from_seq"] == 1


def test_oversized_frame_is_rejected(h):
    with h.control() as cws, h.stream() as sws:
        ctl = Channel(cws)
        student = Student(h, sws)
        student.hello(create(ctl)["payload"]["stream_token"])
        sws.send_bytes(b"{" + b" " * 400_000)
        err = student.ch.expect("error")["payload"]
        assert (err["code"], err["subcode"]) == ("FRAME_REJECTED", "TOO_LARGE")


def test_flooding_client_is_disconnected(h):
    with h.control() as cws, h.stream() as sws:
        ctl = Channel(cws)
        student = Student(h, sws)
        student.hello(create(ctl)["payload"]["stream_token"])
        for _ in range(60):  # the clock does not move: far above 5 FPS
            sws.send_bytes(scene())
        student.ch.expect("stream.closed", reason="RATE_LIMITED", limit=200)


def test_snapshot_disabled_by_default(h):
    with h.control() as ws:
        ctl = Channel(ws)
        sid = create(ctl)["session_id"]
        ctl.send("session.snapshot.request", session_id=sid)
        assert ctl.expect("error")["payload"]["code"] == "SNAPSHOT_UNAVAILABLE"


def test_snapshot_when_enabled_returns_the_latest_frame():
    with (
        Harness(KISIKONTROL__PRIVACY__ALLOW_PROCTOR_SNAPSHOT="true") as h,
        h.control() as cws,
        h.stream() as sws,
    ):
        ctl = Channel(cws)
        created = create(ctl)
        student = Student(h, sws)
        student.hello(created["payload"]["stream_token"])
        student.frame(who="A", brightness=111)
        ctl.send("session.snapshot.request", session_id=created["session_id"])
        snap = ctl.expect("session.snapshot")["payload"]
        assert json.loads(base64.b64decode(snap["data_base64"]))["brightness"] == 111


def test_biometrics_are_wiped_when_the_session_ends(h):
    with h.control() as cws, h.stream() as sws:
        ctl = Channel(cws)
        created = create(ctl)
        Student(h, sws).hello(created["payload"]["stream_token"])
        session = h.manager.sessions[created["session_id"]]
        assert session._official is not None
        ctl.send("session.end", {"reason": "EXAM_CANCELLED"}, session_id=session.id)
        ctl.expect("session.report")
        assert session._official is None
        assert session._template is None
        assert session._last_jpeg is None


def test_logs_never_contain_tokens_or_images(h, capsys):
    from kisikontrol.infra.logging import configure_logging

    configure_logging("DEBUG", json_output=True)
    with h.control() as cws, h.stream() as sws:
        ctl = Channel(cws)
        created = create(ctl)
        student = Student(h, sws)
        student.hello(created["payload"]["stream_token"])
        student.frames(3)
    out = capsys.readouterr().out
    assert created["payload"]["stream_token"] not in out
    assert reference()["data_base64"] not in out
    assert API_KEY not in out


def test_health_metrics_and_sdk(h):
    r = h.client.get("/health")
    assert r.status_code == 200
    assert r.json()["ready"] is True
    assert "kisikontrol_frames_received" in h.client.get("/metrics").text
    sdk = h.client.get("/sdk/kisikontrol-client.js")
    assert sdk.status_code == 200
    assert "javascript" in sdk.headers["content-type"]


def test_candidate_can_start_again_right_after_the_session_ended(h):
    with h.control() as ws:
        ctl = Channel(ws)
        sid = create(ctl, candidate="S9")["session_id"]
        ctl.send("session.end", {"reason": "EXAM_CANCELLED"}, session_id=sid)
        ctl.expect("session.report")
        # no tick in between: the slot must be free immediately
        again = create(ctl, candidate="S9")
        assert again["session_id"] != sid

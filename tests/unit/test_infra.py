"""Configuration, protocol parsing, tokens and log redaction."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from kisikontrol.infra import protocol as p
from kisikontrol.infra.clock import ManualClock, iso
from kisikontrol.infra.config import env_overrides, load_settings
from kisikontrol.infra.logging import redact
from kisikontrol.infra.tokens import api_key_matches, new_stream_token, token_hash

ROOT = Path(__file__).resolve().parents[2]


# ------------------------------------------------------------------ config


def test_code_defaults_match_the_specification():
    s = load_settings(None, {})
    v = s.monitoring.violations
    assert v["USER_MISSING"].tolerance_s == 3.0
    assert v["MULTIPLE_FACES"].tolerance_s == 2.0
    assert v["SPOOFING_ATTEMPT"].tolerance_s == 5.0
    assert s.matching.threshold == 0.85
    assert s.stream.target_fps == 2.0


@pytest.mark.parametrize("name", ["default.toml", "demo.toml"])
def test_shipped_config_files_are_valid(name):
    load_settings(ROOT / "config" / name, {})


def test_environment_overrides_toml_and_parses_json_values():
    s = load_settings(
        ROOT / "config" / "default.toml",
        {
            "KISIKONTROL__SERVER__CONTROL_API_KEY": "abc",
            "KISIKONTROL__WORKERS__COUNT": "48",
            "KISIKONTROL__PRIVACY__ALLOW_PROCTOR_SNAPSHOT": "true",
            "KISIKONTROL__MONITORING__VIOLATIONS__USER_MISSING__TOLERANCE_S": "4.5",
            "KISIKONTROL__SERVER__STREAM_ALLOWED_ORIGINS": '["https://a", "https://b"]',
        },
    )
    assert s.server.control_api_key.get_secret_value() == "abc"
    assert s.workers.count == 48
    assert s.privacy.allow_proctor_snapshot is True
    assert s.monitoring.violations["USER_MISSING"].tolerance_s == 4.5
    assert s.monitoring.violations["MULTIPLE_FACES"].tolerance_s == 2.0  # untouched
    assert s.server.stream_allowed_origins == ["https://a", "https://b"]


def test_secret_is_not_printed():
    s = load_settings(None, {"KISIKONTROL__SERVER__CONTROL_API_KEY": "super-secret"})
    assert "super-secret" not in repr(s)


def test_unknown_keys_and_codes_are_rejected(tmp_path):
    bad = tmp_path / "bad.toml"
    bad.write_text("[server]\nprot = 1\n")
    with pytest.raises(ValidationError):
        load_settings(bad, {})
    with pytest.raises(ValidationError):
        load_settings(None, {"KISIKONTROL__MONITORING__VIOLATIONS__NOT_A_CODE__TOLERANCE_S": "1"})


def test_env_overrides_ignore_other_variables():
    assert env_overrides({"PATH": "/bin", "KISIKONTROL__": "x"}) == {}


def test_stream_url_default():
    s = load_settings(None, {"KISIKONTROL__SERVER__HOST": "0.0.0.0"})
    assert s.server.stream_url() == "ws://localhost:8080/v1/stream"


# ------------------------------------------------------------------ protocol


def envelope(msg_type: str, payload: dict, **kw) -> str:
    return json.dumps({"v": 1, "type": msg_type, "id": "m1", "payload": payload, **kw})


def test_parse_valid_message():
    env, payload = p.parse(
        envelope("session.create", {"exam_id": "E", "candidate_id": "C", "extra": 1}), p.CONTROL_IN
    )
    assert env.type == "session.create"
    assert isinstance(payload, p.SessionCreate)
    assert payload.mode.value == "OFFICIAL_PHOTO"


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        ("{", "INVALID_MESSAGE"),
        ('"text"', "INVALID_MESSAGE"),
        (json.dumps({"v": 9, "type": "ping", "id": "x"}), "UNSUPPORTED_VERSION"),
        (json.dumps({"v": 1, "type": "ping"}), "INVALID_MESSAGE"),
        (envelope("unknown", {}), "INVALID_MESSAGE"),
        (envelope("session.end", {"reason": "BORED"}), "INVALID_MESSAGE"),
    ],
)
def test_parse_errors(raw, code):
    with pytest.raises(p.ProtocolError) as exc:
        p.parse(raw, p.CONTROL_IN)
    assert exc.value.code == code


def test_stream_channel_does_not_accept_control_commands():
    with pytest.raises(p.ProtocolError):
        p.parse(envelope("session.create", {"exam_id": "E", "candidate_id": "C"}), p.STREAM_IN)


def test_encode_produces_a_valid_envelope():
    raw = p.encode("pong", p.Pong(ref_id="x"), session_id="s", seq=3)
    data = json.loads(raw)
    assert data["v"] == 1
    assert data["seq"] == 3
    assert data["payload"] == {"ref_id": "x"}
    assert data["ts"].endswith("Z")


def test_schema_lists_every_message_type():
    schema = p.json_schema()
    for channel, registry in p.REGISTRIES.items():
        assert set(schema["channels"][channel]) == set(registry)
    json.dumps(schema)


# ------------------------------------------------------------------ tokens, clock, logs


def test_tokens_are_unique_long_and_hashed():
    tokens = {new_stream_token() for _ in range(100)}
    assert len(tokens) == 100
    t = next(iter(tokens))
    assert len(t) >= 32
    assert token_hash(t) != t
    assert len(token_hash(t)) == 64


def test_api_key_comparison():
    assert api_key_matches("k", "k")
    assert not api_key_matches("k", "x")
    assert not api_key_matches(None, "x")
    assert not api_key_matches("", "")


def test_manual_clock():
    c = ManualClock(start=10)
    c.advance(5)
    assert c.now() == 15
    assert iso(c.to_wall(15)) == "2026-12-07T09:00:05.000Z"
    with pytest.raises(ValueError, match="backwards"):
        c.advance(-1)


def test_redaction():
    event = {
        "event": "x",
        "stream_token": "kk_st_secret",
        "payload": {"reference_image": {"data_base64": "AAAA"}, "ok": 1},
        "blob": b"12345",
        "long": "y" * 1000,
    }
    out = redact(None, "info", dict(event))
    assert out["stream_token"] == "[redacted]"
    assert out["payload"]["reference_image"] == "[redacted]"
    assert out["payload"]["ok"] == 1
    assert out["blob"] == "<5 bytes>"
    assert len(out["long"]) < 400

"""Test harness: the real FastAPI app with a scripted model pool and a manual clock."""

from __future__ import annotations

import base64
import json
import uuid
from typing import Any

from starlette.testclient import TestClient, WebSocketTestSession

from kisikontrol.infra.clock import ManualClock
from kisikontrol.infra.config import Settings, load_settings
from kisikontrol.main import create_app
from support.scripted import ScriptedInference, scene

API_KEY = "test-key-0123456789"
ORIGIN = "http://localhost:8000"


def make_settings(**env: str) -> Settings:
    environ = {"KISIKONTROL__SERVER__CONTROL_API_KEY": API_KEY, **env}
    return load_settings(None, environ)


def msg(
    msg_type: str, payload: dict[str, Any] | None = None, session_id: str | None = None
) -> dict[str, Any]:
    return {
        "v": 1,
        "type": msg_type,
        "id": str(uuid.uuid4()),
        "ts": "2026-12-07T09:00:00.000Z",
        "session_id": session_id,
        "seq": None,
        "payload": payload or {},
    }


def reference(**kw: Any) -> dict[str, str]:
    return {"format": "jpeg", "data_base64": base64.b64encode(scene(**kw)).decode()}


class Channel:
    """Wraps a test WebSocket and keeps every message it received."""

    def __init__(self, ws: WebSocketTestSession) -> None:
        self.ws = ws
        self.log: list[dict[str, Any]] = []
        self._unread: list[dict[str, Any]] = []

    def send(
        self, msg_type: str, payload: dict[str, Any] | None = None, session_id: str | None = None
    ) -> str:
        m = msg(msg_type, payload, session_id)
        self.ws.send_text(json.dumps(m))
        return str(m["id"])

    def recv(self) -> dict[str, Any]:
        if self._unread:
            return self._unread.pop(0)
        m = json.loads(self.ws.receive_text())
        self.log.append(m)
        return m

    def expect(self, msg_type: str, limit: int = 60, **match: Any) -> dict[str, Any]:
        """Read until a message of ``msg_type`` whose payload contains ``match`` arrives.
        Messages skipped on the way are kept and can still be read later."""
        skipped: list[dict[str, Any]] = []
        for _ in range(limit):
            m = self.recv()
            if m["type"] == msg_type and all(m["payload"].get(k) == v for k, v in match.items()):
                self._unread = skipped + self._unread
                return m
            skipped.append(m)
        raise AssertionError(f"{msg_type} {match} not received; got {[x['type'] for x in skipped]}")

    def types(self) -> list[str]:
        return [m["type"] for m in self.log]


class Harness:
    def __init__(self, **env: str) -> None:
        self.clock = ManualClock()
        self.inference = ScriptedInference()
        self.settings = make_settings(**env)
        self.app = create_app(self.settings, inference=self.inference, clock=self.clock)
        self.client = TestClient(self.app)

    def __enter__(self) -> Harness:
        self.client.__enter__()
        return self

    def __exit__(self, *exc: object) -> None:
        self.client.__exit__(*exc)

    @property
    def manager(self):  # type: ignore[no-untyped-def]
        return self.app.state.services.manager

    def tick(self) -> None:
        self.client.portal.call(self.manager.tick)

    def control(self, key: str | None = API_KEY):  # type: ignore[no-untyped-def]
        headers = {"authorization": f"Bearer {key}"} if key else {}
        return self.client.websocket_connect("/v1/control", headers=headers)

    def stream(self, origin: str = ORIGIN):  # type: ignore[no-untyped-def]
        return self.client.websocket_connect("/v1/stream", headers={"origin": origin})


class Student:
    """A scripted browser on the stream channel."""

    def __init__(self, harness: Harness, ws: WebSocketTestSession) -> None:
        self.h = harness
        self.ch = Channel(ws)

    def hello(self, token: str) -> dict[str, Any]:
        self.ch.send("stream.hello", {"stream_token": token, "client": {"sdk_version": "test"}})
        return self.ch.expect("stream.ready")

    def frame(self, step: float = 0.5, **kw: Any) -> dict[str, Any]:
        """Advance the clock, send one scene frame and wait until it was processed."""
        self.h.clock.advance(step)
        self.ch.ws.send_bytes(scene(**kw))
        return self.ch.expect("frame.result")

    def frames(self, n: int, step: float = 0.5, **kw: Any) -> None:
        for _ in range(n):
            self.frame(step, **kw)


def create(
    ctl: Channel, candidate: str = "S1", mode: str = "OFFICIAL_PHOTO", **ref: Any
) -> dict[str, Any]:
    payload: dict[str, Any] = {"exam_id": "BIM453-FINAL", "candidate_id": candidate, "mode": mode}
    if mode == "OFFICIAL_PHOTO":
        payload["reference_image"] = reference(**ref)
    ctl.send("session.create", payload)
    return ctl.expect("session.created")

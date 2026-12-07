"""WebSocket protocol v1 - the code form of docs/04-protocol.md.

Every text message is an :class:`Envelope`; ``payload`` is validated against the model
registered for its ``type`` on that channel and direction. The JSON Schema exported by
:func:`json_schema` is committed as ``docs/schema/protocol-v1.json`` and the contract
tests validate every example in the protocol document against these models.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from kisikontrol.domain.models import (
    FailureReason,
    Hint,
    SessionMode,
    SessionState,
    VerificationStatus,
    ViolationCode,
    WarningCode,
)
from kisikontrol.infra.clock import iso

PROTOCOL_VERSION = 1
MAX_ID = 128


class _Payload(BaseModel):
    # Unknown fields are ignored (forward compatibility, docs/04-protocol.md section 7).
    model_config = ConfigDict(extra="ignore", frozen=True)


class Empty(_Payload):
    pass


# ============================================================ control: e-Sınav -> server


class ReferenceImage(_Payload):
    format: Literal["jpeg", "png"]
    data_base64: str = Field(min_length=1)


class SessionCreate(_Payload):
    exam_id: str = Field(min_length=1, max_length=MAX_ID)
    candidate_id: str = Field(min_length=1, max_length=MAX_ID)
    mode: SessionMode = SessionMode.OFFICIAL_PHOTO
    reference_image: ReferenceImage | None = None


EndReason = Literal["EXAM_FINISHED", "EXAM_CANCELLED", "CANDIDATE_LEFT", "PROCTOR_ENDED"]


class SessionEnd(_Payload):
    reason: EndReason = "EXAM_FINISHED"


class ResumeItem(_Payload):
    session_id: str
    last_seq: int = Field(ge=0)


class ControlResume(_Payload):
    sessions: list[ResumeItem] = Field(max_length=10_000)


# ============================================================ control: server -> e-Sınav


class Ack(_Payload):
    ref_id: str


class SessionCreated(_Payload):
    ref_id: str
    exam_id: str
    candidate_id: str
    mode: SessionMode
    stream_url: str
    stream_token: str
    expires_at: str


class StateChanged(_Payload):
    previous: SessionState | None
    current: SessionState
    reason: str


ClientEventCode = Literal[
    "CAMERA_PERMISSION_DENIED",
    "CAMERA_NOT_FOUND",
    "CAMERA_ENDED",
    "PAGE_HIDDEN",
    "PAGE_VISIBLE",
    "WINDOW_BLUR",
    "WINDOW_FOCUS",
]


class StreamStatus(_Payload):
    connected: bool
    client_event: ClientEventCode | None = None
    camera_label: str | None = None


class WarningMsg(_Payload):
    code: WarningCode
    active: bool
    details: dict[str, float | int | str] = Field(default_factory=dict)


class VerificationResult(_Payload):
    status: VerificationStatus
    confidence: float | None = None
    reason: FailureReason | None = None
    reverification: bool = False


class ViolationStartedMsg(_Payload):
    violation_id: str
    code: ViolationCode
    condition_since: str
    tolerance_s: float
    details: dict[str, float | int | str] = Field(default_factory=dict)


class ViolationEndedMsg(_Payload):
    violation_id: str
    code: ViolationCode
    duration_s: float


class SessionStatus(_Payload):
    state: SessionState
    stream_connected: bool
    analysis_fps: float
    active_violations: list[ViolationCode]
    active_warnings: list[WarningCode] = Field(default_factory=list)
    risk_score: int = 0
    risk_level: Literal["LOW", "MEDIUM", "HIGH"] = "LOW"


class ReportViolation(_Payload):
    violation_id: str
    code: ViolationCode
    started_at: str
    duration_s: float | None
    """``None`` while still active."""


class SessionReport(_Payload):
    exam_id: str
    candidate_id: str
    mode: SessionMode
    verification: VerificationResult | None
    started_at: str
    ended_at: str
    end_reason: str
    monitored_s: float
    risk_score: int
    risk_level: Literal["LOW", "MEDIUM", "HIGH"]
    violations: list[ReportViolation]
    totals_s: dict[str, float]


class SessionSnapshot(_Payload):
    ref_id: str
    format: Literal["jpeg"] = "jpeg"
    data_base64: str
    captured_at: str


ErrorCode = Literal[
    "INVALID_MESSAGE",
    "UNSUPPORTED_VERSION",
    "UNAUTHORIZED",
    "FORBIDDEN_ORIGIN",
    "INVALID_TOKEN",
    "INVALID_STATE",
    "UNKNOWN_SESSION",
    "SESSION_ALREADY_ACTIVE",
    "CAPACITY_EXCEEDED",
    "REFERENCE_INVALID",
    "FRAME_REJECTED",
    "RATE_LIMITED",
    "EVENTS_LOST",
    "SNAPSHOT_UNAVAILABLE",
    "INTERNAL_ERROR",
]


class ErrorMsg(_Payload):
    code: ErrorCode
    subcode: str | None = None
    message: str
    ref_id: str | None = None
    fatal: bool = False
    details: dict[str, Any] = Field(default_factory=dict)


class Pong(_Payload):
    ref_id: str


# ============================================================ stream: browser -> server


class ClientInfo(_Payload):
    sdk_version: str = Field(default="unknown", max_length=32)
    user_agent: str = Field(default="", max_length=512)
    camera_label: str = Field(default="", max_length=256)
    width: int = Field(default=0, ge=0, le=10_000)
    height: int = Field(default=0, ge=0, le=10_000)


class StreamHello(_Payload):
    stream_token: str = Field(min_length=10, max_length=256)
    client: ClientInfo = Field(default_factory=ClientInfo)


class ClientEvent(_Payload):
    code: ClientEventCode


# ============================================================ stream: server -> browser


class StreamReady(_Payload):
    target_fps: float
    width: int
    height: int
    jpeg_quality: float
    send_overlay: bool = True


class HintMsg(_Payload):
    code: Hint
    message: str
    progress: float | None = None
    """Verification progress 0..1 while verifying."""


class OverlayFace(_Payload):
    x: float
    y: float
    w: float
    h: float
    """Normalised to 0..1 of the frame."""
    primary: bool = False


class FrameResult(_Payload):
    faces: list[OverlayFace]
    brightness: float
    state: SessionState


StreamCloseReason = Literal[
    "SESSION_ENDED", "REPLACED_BY_NEW_CONNECTION", "RATE_LIMITED", "SERVER_SHUTDOWN"
]


class StreamClosed(_Payload):
    reason: StreamCloseReason


# ============================================================ registries

CONTROL_IN: dict[str, type[_Payload]] = {
    "session.create": SessionCreate,
    "monitoring.start": Empty,
    "verification.retry": Empty,
    "session.end": SessionEnd,
    "session.snapshot.request": Empty,
    "control.resume": ControlResume,
    "ping": Empty,
}
CONTROL_OUT: dict[str, type[_Payload]] = {
    "ack": Ack,
    "session.created": SessionCreated,
    "state.changed": StateChanged,
    "stream.status": StreamStatus,
    "warning": WarningMsg,
    "verification.result": VerificationResult,
    "violation.started": ViolationStartedMsg,
    "violation.ended": ViolationEndedMsg,
    "session.status": SessionStatus,
    "session.report": SessionReport,
    "session.snapshot": SessionSnapshot,
    "error": ErrorMsg,
    "pong": Pong,
}
STREAM_IN: dict[str, type[_Payload]] = {
    "stream.hello": StreamHello,
    "client.event": ClientEvent,
    "ping": Empty,
}
STREAM_OUT: dict[str, type[_Payload]] = {
    "stream.ready": StreamReady,
    "stream.config": StreamReady,
    "hint": HintMsg,
    "frame.result": FrameResult,
    "stream.closed": StreamClosed,
    "error": ErrorMsg,
    "pong": Pong,
}
REGISTRIES = {
    "control_in": CONTROL_IN,
    "control_out": CONTROL_OUT,
    "stream_in": STREAM_IN,
    "stream_out": STREAM_OUT,
}

# Commands that must name a session.
SESSION_COMMANDS = frozenset(
    {"monitoring.start", "verification.retry", "session.end", "session.snapshot.request"}
)


class Envelope(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    v: int
    type: str = Field(min_length=1, max_length=64)
    id: str = Field(min_length=1, max_length=64)
    ts: str | None = None
    session_id: str | None = Field(default=None, max_length=64)
    seq: int | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class ProtocolError(Exception):
    def __init__(self, code: ErrorCode, message: str, ref_id: str | None = None) -> None:
        super().__init__(message)
        self.code: ErrorCode = code
        self.message = message
        self.ref_id = ref_id


def parse(raw: str | bytes, registry: dict[str, type[_Payload]]) -> tuple[Envelope, _Payload]:
    """Validate an incoming message. Raises :class:`ProtocolError` with a protocol code."""
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ProtocolError("INVALID_MESSAGE", "message is not valid JSON") from exc
    if not isinstance(data, dict):
        raise ProtocolError("INVALID_MESSAGE", "message must be a JSON object")
    ref = data.get("id") if isinstance(data.get("id"), str) else None
    if data.get("v") != PROTOCOL_VERSION:
        raise ProtocolError(
            "UNSUPPORTED_VERSION", f"protocol version must be {PROTOCOL_VERSION}", ref
        )
    try:
        envelope = Envelope.model_validate(data)
    except ValidationError as exc:
        raise ProtocolError("INVALID_MESSAGE", _summary(exc), ref) from exc
    model = registry.get(envelope.type)
    if model is None:
        raise ProtocolError("INVALID_MESSAGE", f"unknown message type {envelope.type!r}", ref)
    try:
        payload = model.model_validate(envelope.payload)
    except ValidationError as exc:
        raise ProtocolError("INVALID_MESSAGE", _summary(exc), ref) from exc
    return envelope, payload


def _summary(exc: ValidationError) -> str:
    parts = []
    for err in exc.errors()[:3]:
        loc = ".".join(str(p) for p in err["loc"])
        parts.append(f"{loc}: {err['msg']}" if loc else err["msg"])
    return "; ".join(parts)


def encode(
    msg_type: str,
    payload: BaseModel,
    *,
    session_id: str | None = None,
    seq: int | None = None,
    ts: datetime | None = None,
) -> str:
    body = {
        "v": PROTOCOL_VERSION,
        "type": msg_type,
        "id": str(uuid.uuid4()),
        "ts": iso(ts) if ts else iso(datetime.now().astimezone()),
        "session_id": session_id,
        "seq": seq,
        "payload": payload.model_dump(mode="json"),
    }
    return json.dumps(body, ensure_ascii=False, separators=(",", ":"))


def json_schema() -> dict[str, Any]:
    """One JSON Schema document describing every message of protocol v1."""
    defs: dict[str, Any] = {}
    channels: dict[str, dict[str, str]] = {}
    for channel, registry in REGISTRIES.items():
        channels[channel] = {}
        for msg_type, model in registry.items():
            schema = model.model_json_schema(ref_template="#/$defs/{model}")
            for name, sub in schema.pop("$defs", {}).items():
                defs[name] = sub
            defs[model.__name__] = schema
            channels[channel][msg_type] = f"#/$defs/{model.__name__}"
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "KisiKontrol protocol v1",
        "description": "Envelope plus payload schemas per channel and message type.",
        "envelope": Envelope.model_json_schema(),
        "channels": channels,
        "$defs": dict(sorted(defs.items())),
    }

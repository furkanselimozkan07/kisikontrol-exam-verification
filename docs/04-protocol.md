# 04 — WebSocket protocol (v1)

> **Why this document exists.** KisiKontrol and e-Sınav are built by different teams.
> A precise contract lets both sides work in parallel (*contract-first*). Every JSON
> example below is validated against the code by `tests/contract/` — if the document
> and the implementation drift apart, CI fails. The machine-readable schema is
> [`docs/schema/protocol-v1.json`](schema/protocol-v1.json).

## 1. Two channels

| | Control channel | Stream channel |
|---|---|---|
| URL | `wss://<host>/v1/control` | `wss://<host>/v1/stream` |
| Who connects | the e-Sınav **backend** (server to server) | the student's **browser** (via the SDK) |
| Authentication | `Authorization: Bearer <API key>` on the handshake | `stream_token` in the first message |
| Carries | session commands, official photo ↑ · state, verification, violations ↓ | JPEG frames ↑ · guidance hints, face overlay ↓ |
| Sessions | many per connection (`session_id`) | exactly one |
| Trust | trusted | **untrusted** (controlled by the student) |

**Why two channels?** It is a trust boundary (ADR-0009). If the reference photo or the
violation events passed through the student's browser, the student could replace or
suppress them. Trusted data flows server-to-server; the browser only sends pixels.

## 2. Envelope

Every **text** message on both channels has the same outer shape:

| Field | Type | Meaning |
|---|---|---|
| `v` | int | Protocol version, `1`. Anything else → `UNSUPPORTED_VERSION` |
| `type` | string | Message type, `area.action` |
| `id` | string | Unique message id (UUID recommended); replies refer to it as `ref_id` |
| `ts` | string \| null | ISO-8601 UTC send time (informational, never used for decisions) |
| `session_id` | string \| null | Set on every session-related message |
| `seq` | int \| null | Per-session, strictly increasing number on server **events** (control channel) |
| `payload` | object | Type-specific content |

Receivers **must ignore** unknown fields and unknown message types (forward compatibility).
Frames on the stream channel are **binary** messages, each one raw JPEG file.

---

## 3. Control channel

### 3.1 e-Sınav → KisiKontrol

#### `session.create`
```json
{
  "v": 1,
  "type": "session.create",
  "id": "a1b2c3d4-0000-4000-8000-000000000001",
  "ts": "2026-12-07T09:00:00.000Z",
  "session_id": null,
  "seq": null,
  "payload": {
    "exam_id": "BIM453-FINAL-2026",
    "candidate_id": "12343613014",
    "mode": "OFFICIAL_PHOTO",
    "reference_image": { "format": "jpeg", "data_base64": "/9j/4AAQSkZJRgABAQAAAQABAAD..." }
  }
}
```
- `mode`: `OFFICIAL_PHOTO` (default — official registry photo, ADR-0010) or `ENROLLMENT_ONLY`
  (no photo; `reference_image` omitted). The photo must contain exactly one clear face.
- Reply: `session.created`, or `error` with `REFERENCE_INVALID`, `SESSION_ALREADY_ACTIVE`
  or `CAPACITY_EXCEEDED`.

#### `monitoring.start`, `verification.retry`, `session.snapshot.request`
Empty payload, `session_id` required.
- `monitoring.start` — the exam screen opened; only valid in `VERIFIED`.
- `verification.retry` — the proctor allows another attempt; only valid in `VERIFICATION_FAILED`.
- `session.snapshot.request` — the proctor asks for the latest camera frame (ADR-0012;
  returns `SNAPSHOT_UNAVAILABLE` unless enabled).

```json
{
  "v": 1,
  "type": "monitoring.start",
  "id": "a1b2c3d4-0000-4000-8000-000000000002",
  "ts": "2026-12-07T09:01:30.000Z",
  "session_id": "5d2b8c71-3e4f-4a6b-9c8d-1e2f3a4b5c6d",
  "seq": null,
  "payload": {}
}
```

#### `session.end`
```json
{
  "v": 1,
  "type": "session.end",
  "id": "a1b2c3d4-0000-4000-8000-000000000009",
  "ts": "2026-12-07T10:30:00.000Z",
  "session_id": "5d2b8c71-3e4f-4a6b-9c8d-1e2f3a4b5c6d",
  "seq": null,
  "payload": { "reason": "EXAM_FINISHED" }
}
```
`reason`: `EXAM_FINISHED` · `EXAM_CANCELLED` · `CANDIDATE_LEFT` · `PROCTOR_ENDED`.
KisiKontrol **never** ends an exam on its own initiative (V-05).

#### `control.resume`
After a reconnect, ask for the events missed since `last_seq`:
```json
{
  "v": 1,
  "type": "control.resume",
  "id": "a1b2c3d4-0000-4000-8000-000000000010",
  "ts": "2026-12-07T09:20:00.000Z",
  "session_id": null,
  "seq": null,
  "payload": { "sessions": [ { "session_id": "5d2b8c71-3e4f-4a6b-9c8d-1e2f3a4b5c6d", "last_seq": 41 } ] }
}
```
Buffered events with `seq > last_seq` are re-sent in order. If some are no longer buffered,
an `EVENTS_LOST` error with the missing range comes first. Clients should drop duplicates by `seq`.

#### `ping`
Empty payload; answered by `pong`.

### 3.2 KisiKontrol → e-Sınav

#### `ack`
Successful reply to `monitoring.start`, `verification.retry` and `session.end`.
```json
{
  "v": 1,
  "type": "ack",
  "id": "b0000000-0000-4000-8000-000000000001",
  "ts": "2026-12-07T09:01:30.010Z",
  "session_id": "5d2b8c71-3e4f-4a6b-9c8d-1e2f3a4b5c6d",
  "seq": null,
  "payload": { "ref_id": "a1b2c3d4-0000-4000-8000-000000000002" }
}
```

#### `session.created`
```json
{
  "v": 1,
  "type": "session.created",
  "id": "b0000000-0000-4000-8000-000000000002",
  "ts": "2026-12-07T09:00:00.400Z",
  "session_id": "5d2b8c71-3e4f-4a6b-9c8d-1e2f3a4b5c6d",
  "seq": 1,
  "payload": {
    "ref_id": "a1b2c3d4-0000-4000-8000-000000000001",
    "exam_id": "BIM453-FINAL-2026",
    "candidate_id": "12343613014",
    "mode": "OFFICIAL_PHOTO",
    "stream_url": "wss://kisikontrol.example.edu.tr/v1/stream",
    "stream_token": "kk_st_9f3c1e7a2b8d4f60a1c2e3d4b5a69788",
    "expires_at": "2026-12-07T09:15:00.400Z"
  }
}
```
e-Sınav passes `stream_url` and `stream_token` to the student's exam page. If the browser
does not connect before `expires_at`, the session ends with reason `IDLE_TIMEOUT`. Once
connected, the token stays valid for reconnects until the session ends.

#### `state.changed`
```json
{
  "v": 1,
  "type": "state.changed",
  "id": "b0000000-0000-4000-8000-000000000003",
  "ts": "2026-12-07T09:00:20.000Z",
  "session_id": "5d2b8c71-3e4f-4a6b-9c8d-1e2f3a4b5c6d",
  "seq": 3,
  "payload": { "previous": "CREATED", "current": "VERIFYING", "reason": "STREAM_CONNECTED" }
}
```
States: `CREATED` · `VERIFYING` · `VERIFICATION_FAILED` · `VERIFIED` · `MONITORING` · `ENDED`
(`previous` is `null` for the first event). Typical `reason` values: `CREATED`,
`STREAM_CONNECTED`, `STREAM_RECONNECTED`, `VERIFIED`, `REVERIFIED`, `MONITORING_STARTED`,
`RETRY`, a `FailureReason`, an end reason, `IDLE_TIMEOUT`, `SERVER_SHUTDOWN`.

#### `stream.status`
The student's connection, plus browser events (informational only — the browser is untrusted).
```json
{
  "v": 1,
  "type": "stream.status",
  "id": "b0000000-0000-4000-8000-000000000004",
  "ts": "2026-12-07T09:25:00.000Z",
  "session_id": "5d2b8c71-3e4f-4a6b-9c8d-1e2f3a4b5c6d",
  "seq": 22,
  "payload": { "connected": true, "client_event": "PAGE_HIDDEN", "camera_label": null }
}
```
`client_event`: `CAMERA_PERMISSION_DENIED` · `CAMERA_NOT_FOUND` · `CAMERA_ENDED` ·
`PAGE_HIDDEN` · `PAGE_VISIBLE` · `WINDOW_BLUR` · `WINDOW_FOCUS` · `null`.

#### `warning`
```json
{
  "v": 1,
  "type": "warning",
  "id": "b0000000-0000-4000-8000-000000000005",
  "ts": "2026-12-07T09:00:22.000Z",
  "session_id": "5d2b8c71-3e4f-4a6b-9c8d-1e2f3a4b5c6d",
  "seq": 4,
  "payload": { "code": "LOW_LIGHT", "active": true, "details": { "brightness": 31.4 } }
}
```
`code`: `LOW_LIGHT` (immediately during verification, after 5 s while monitoring) ·
`LOOKING_AWAY` (monitoring, 5 s). `active: false` ends the warning.

#### `verification.result`
```json
{
  "v": 1,
  "type": "verification.result",
  "id": "b0000000-0000-4000-8000-000000000006",
  "ts": "2026-12-07T09:00:27.500Z",
  "session_id": "5d2b8c71-3e4f-4a6b-9c8d-1e2f3a4b5c6d",
  "seq": 6,
  "payload": { "status": "VERIFIED", "confidence": 0.93, "reason": null, "reverification": false }
}
```
- `status`: `VERIFIED` (matched the official photo) · `ENROLLED` (no photo; template only) · `FAILED`.
- `reason` when `FAILED`: `TIMEOUT_NO_MATCH` · `TIMEOUT_NO_FACE` · `TIMEOUT_LOW_LIGHT` · `LIVENESS_FAILED`.
- `reverification: true` — after a stream reconnect (V-10).

#### `violation.started`
```json
{
  "v": 1,
  "type": "violation.started",
  "id": "b0000000-0000-4000-8000-000000000007",
  "ts": "2026-12-07T09:15:13.000Z",
  "session_id": "5d2b8c71-3e4f-4a6b-9c8d-1e2f3a4b5c6d",
  "seq": 18,
  "payload": {
    "violation_id": "c0000000-0000-4000-8000-000000000001",
    "code": "MULTIPLE_FACES",
    "condition_since": "2026-12-07T09:15:11.000Z",
    "tolerance_s": 2.0,
    "details": { "face_count": 2 }
  }
}
```
`code`: `USER_MISSING` · `MULTIPLE_FACES` · `IDENTITY_MISMATCH` · `SPOOFING_ATTEMPT` ·
`STREAM_INTERRUPTED`. `condition_since` is when the condition began; the event is sent once
it has lasted `tolerance_s`. Events **never contain images**.

#### `violation.ended`
```json
{
  "v": 1,
  "type": "violation.ended",
  "id": "b0000000-0000-4000-8000-000000000008",
  "ts": "2026-12-07T09:15:20.000Z",
  "session_id": "5d2b8c71-3e4f-4a6b-9c8d-1e2f3a4b5c6d",
  "seq": 19,
  "payload": { "violation_id": "c0000000-0000-4000-8000-000000000001", "code": "MULTIPLE_FACES", "duration_s": 9.0 }
}
```

#### `session.status`
Periodic summary (every `session.status_interval_s`, default 5 s).
```json
{
  "v": 1,
  "type": "session.status",
  "id": "b0000000-0000-4000-8000-000000000009",
  "ts": "2026-12-07T09:15:15.000Z",
  "session_id": "5d2b8c71-3e4f-4a6b-9c8d-1e2f3a4b5c6d",
  "seq": 20,
  "payload": {
    "state": "MONITORING",
    "stream_connected": true,
    "analysis_fps": 2.0,
    "active_violations": ["MULTIPLE_FACES"],
    "active_warnings": [],
    "risk_score": 23,
    "risk_level": "MEDIUM"
  }
}
```
`risk_score` (0–100) only helps the proctor prioritise; it is not a decision (`domain/scoring.py`).

#### `session.report`
Sent once when the session ends.
```json
{
  "v": 1,
  "type": "session.report",
  "id": "b0000000-0000-4000-8000-000000000011",
  "ts": "2026-12-07T10:30:00.100Z",
  "session_id": "5d2b8c71-3e4f-4a6b-9c8d-1e2f3a4b5c6d",
  "seq": 57,
  "payload": {
    "exam_id": "BIM453-FINAL-2026",
    "candidate_id": "12343613014",
    "mode": "OFFICIAL_PHOTO",
    "verification": { "status": "VERIFIED", "confidence": 0.93, "reason": null, "reverification": false },
    "started_at": "2026-12-07T09:00:00.400Z",
    "ended_at": "2026-12-07T10:30:00.000Z",
    "end_reason": "EXAM_FINISHED",
    "monitored_s": 5310.5,
    "risk_score": 23,
    "risk_level": "MEDIUM",
    "violations": [
      { "violation_id": "c0000000-0000-4000-8000-000000000001", "code": "MULTIPLE_FACES", "started_at": "2026-12-07T09:15:11.000Z", "duration_s": 9.0 }
    ],
    "totals_s": { "MULTIPLE_FACES": 9.0 }
  }
}
```

#### `session.snapshot`
Reply to `session.snapshot.request` (only when `privacy.allow_proctor_snapshot = true`).
The frame is taken from memory and is not stored anywhere.
```json
{
  "v": 1,
  "type": "session.snapshot",
  "id": "b0000000-0000-4000-8000-000000000012",
  "ts": "2026-12-07T09:16:00.000Z",
  "session_id": "5d2b8c71-3e4f-4a6b-9c8d-1e2f3a4b5c6d",
  "seq": null,
  "payload": { "ref_id": "a1b2c3d4-0000-4000-8000-000000000020", "format": "jpeg", "data_base64": "/9j/4AAQ...", "captured_at": "2026-12-07T09:15:59.600Z" }
}
```

#### `error`
```json
{
  "v": 1,
  "type": "error",
  "id": "b0000000-0000-4000-8000-000000000010",
  "ts": "2026-12-07T09:00:00.300Z",
  "session_id": null,
  "seq": null,
  "payload": {
    "code": "REFERENCE_INVALID",
    "subcode": "MULTIPLE_FACES",
    "message": "the reference photo contains more than one face",
    "ref_id": "a1b2c3d4-0000-4000-8000-000000000001",
    "fatal": false,
    "details": {}
  }
}
```

#### `pong`
Payload `{ "ref_id": "<ping id>" }`.

---

## 4. Stream channel

### 4.1 Browser → KisiKontrol

#### `stream.hello` (first message, within `limits.hello_timeout_s` = 5 s)
```json
{
  "v": 1,
  "type": "stream.hello",
  "id": "d0000000-0000-4000-8000-000000000001",
  "ts": "2026-12-07T09:00:19.800Z",
  "session_id": null,
  "seq": null,
  "payload": {
    "stream_token": "kk_st_9f3c1e7a2b8d4f60a1c2e3d4b5a69788",
    "client": { "sdk_version": "1.0.0", "user_agent": "Mozilla/5.0 ...", "camera_label": "Integrated Webcam", "width": 640, "height": 480 }
  }
}
```
An invalid or expired token gets `error` `INVALID_TOKEN` and close code `4401`.

#### Frames (binary)
Each binary message is **one complete JPEG** (no header). The server timestamps it on
arrival; client clocks are never trusted. Limits: `limits.max_frame_bytes` (300 kB) and
`limits.max_client_fps` (5/s, token bucket). Persistent flooding closes the stream with
`stream.closed` `RATE_LIMITED`.

#### `client.event`
```json
{
  "v": 1,
  "type": "client.event",
  "id": "d0000000-0000-4000-8000-000000000002",
  "ts": "2026-12-07T09:20:00.000Z",
  "session_id": "5d2b8c71-3e4f-4a6b-9c8d-1e2f3a4b5c6d",
  "seq": null,
  "payload": { "code": "CAMERA_ENDED" }
}
```
Forwarded to e-Sınav as `stream.status.client_event`. Informational, not a decision input.

### 4.2 KisiKontrol → browser

#### `stream.ready` / `stream.config`
```json
{
  "v": 1,
  "type": "stream.ready",
  "id": "e0000000-0000-4000-8000-000000000001",
  "ts": "2026-12-07T09:00:19.950Z",
  "session_id": "5d2b8c71-3e4f-4a6b-9c8d-1e2f3a4b5c6d",
  "seq": null,
  "payload": { "target_fps": 2.0, "width": 640, "height": 480, "jpeg_quality": 0.75, "send_overlay": true }
}
```
`stream.config` has the same payload and may change the parameters during a session.

#### `hint`
```json
{
  "v": 1,
  "type": "hint",
  "id": "e0000000-0000-4000-8000-000000000002",
  "ts": "2026-12-07T09:00:22.000Z",
  "session_id": "5d2b8c71-3e4f-4a6b-9c8d-1e2f3a4b5c6d",
  "seq": null,
  "payload": { "code": "LOW_LIGHT", "message": "Ortam çok karanlık. Lütfen yüzünüzü aydınlatın.", "progress": 0.0 }
}
```
`code`: `LOW_LIGHT` · `NO_FACE` · `MULTIPLE_FACES` · `FACE_TOO_SMALL` · `LOOK_AT_CAMERA` ·
`HOLD_STILL` · `MATCHING` · `VERIFIED` · `VERIFICATION_FAILED` · `WAITING` · `MONITORING`.
`message` is a default Turkish text; the page may show its own text per `code`. Violation
names are **never** sent to the student, and a suspected photo attack only ever produces the
neutral `HOLD_STILL`.

#### `frame.result`
Face rectangles for the live overlay (normalised 0–1, no biometric data).
```json
{
  "v": 1,
  "type": "frame.result",
  "id": "e0000000-0000-4000-8000-000000000004",
  "ts": "2026-12-07T09:00:22.500Z",
  "session_id": "5d2b8c71-3e4f-4a6b-9c8d-1e2f3a4b5c6d",
  "seq": null,
  "payload": { "faces": [ { "x": 0.36, "y": 0.22, "w": 0.25, "h": 0.4, "primary": true } ], "brightness": 132.5, "state": "VERIFYING" }
}
```

#### `stream.closed`
```json
{
  "v": 1,
  "type": "stream.closed",
  "id": "e0000000-0000-4000-8000-000000000003",
  "ts": "2026-12-07T10:30:00.100Z",
  "session_id": "5d2b8c71-3e4f-4a6b-9c8d-1e2f3a4b5c6d",
  "seq": null,
  "payload": { "reason": "SESSION_ENDED" }
}
```
`reason`: `SESSION_ENDED` · `REPLACED_BY_NEW_CONNECTION` · `RATE_LIMITED` · `SERVER_SHUTDOWN`.

---

## 5. Error codes

| `code` | `subcode` | Channel | fatal | Meaning |
|---|---|---|---|---|
| `INVALID_MESSAGE` | — | both | no | Not JSON, unknown type or schema violation |
| `UNSUPPORTED_VERSION` | — | both | yes | `v` is not 1 |
| `UNAUTHORIZED` | — | control | yes | Missing/wrong API key (close code `4401`) |
| `FORBIDDEN_ORIGIN` | — | stream | yes | Browser origin not allowed (close code `4403`) |
| `INVALID_TOKEN` | — | stream | yes | Stream token unknown or expired (close `4401`) |
| `INVALID_STATE` | — | control | no | Command not allowed in the current state |
| `UNKNOWN_SESSION` | — | control | no | No such `session_id` |
| `SESSION_ALREADY_ACTIVE` | — | control | no | Same exam + candidate already has a session |
| `CAPACITY_EXCEEDED` | — | control | no | Server at `limits.max_sessions` (ADR-0011) |
| `REFERENCE_INVALID` | `DECODE_ERROR` `NO_FACE` `MULTIPLE_FACES` `LOW_QUALITY` `TOO_LARGE` | control | no | Official photo unusable |
| `FRAME_REJECTED` | `TOO_LARGE` `DECODE_ERROR` | stream | no | Frame dropped |
| `RATE_LIMITED` | — | stream | yes | Too many frames |
| `EVENTS_LOST` | — | control | no | Resume gap; `details.from_seq`/`to_seq` |
| `SNAPSHOT_UNAVAILABLE` | — | control | no | Snapshots disabled or no recent frame |
| `INTERNAL_ERROR` | — | both | no | Unexpected failure of one command; other sessions unaffected |

A slow control client whose queue overflows is closed with code `1013`; it reconnects and
uses `control.resume`.

## 6. Example flow

```mermaid
sequenceDiagram
    participant B as Browser (SDK)
    participant E as e-Sınav backend
    participant K as KisiKontrol
    E->>K: session.create (OFFICIAL_PHOTO, photo)
    K-->>E: session.created (stream_url, stream_token) · state.changed CREATED
    E-->>B: exam page (stream_url, stream_token)
    B->>K: stream.hello (token)
    K-->>B: stream.ready
    K-->>E: stream.status connected · state.changed VERIFYING
    loop 2 frames per second
        B->>K: JPEG
        K-->>B: hint · frame.result
    end
    K-->>E: verification.result VERIFIED · state.changed VERIFIED
    E->>K: monitoring.start
    K-->>E: ack · state.changed MONITORING
    Note over B: the student leaves for 10 s
    K-->>E: violation.started USER_MISSING (after 3 s)
    K-->>E: violation.ended USER_MISSING (10 s)
    Note over B: Wi-Fi drops for 8 s
    K-->>E: stream.status disconnected · violation.started STREAM_INTERRUPTED
    B->>K: stream.hello (same token)
    K-->>E: violation.ended · state.changed VERIFYING (STREAM_RECONNECTED)
    K-->>E: verification.result VERIFIED (reverification) · state.changed MONITORING
    E->>K: session.end EXAM_FINISHED
    K-->>B: stream.closed
    K-->>E: ack · state.changed ENDED · session.report
```

## 7. Versioning

- Removing a field or changing its meaning → new major version (`v: 2`).
- Adding an optional field or a new message type → same version; receivers ignore what they
  do not know.
- Every change updates this document, `CHANGELOG.md` and `docs/schema/protocol-v1.json`
  (`uv run python tools/export_schema.py`); the contract tests enforce the sync.

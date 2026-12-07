# 03 — Architecture

> **Why this document exists.** Requirements say *what*; architecture says *how*. It splits the
> system into parts with clear responsibilities and tells you where any piece of code belongs.
> The reasons behind each choice are in [`adr/`](adr/).

## 1. Context

```mermaid
flowchart LR
    subgraph Student["Student laptop (browser)"]
        P["e-Sınav exam page"] --- SDK["kisikontrol-client.js"]
        CAM[("Webcam")] --> SDK
    end
    subgraph Uni["University servers"]
        NGX["nginx (TLS)"]
        subgraph KK["KisiKontrol (Docker)"]
            API["FastAPI / uvicorn<br/>/v1/control · /v1/stream<br/>/health · /metrics · /sdk"]
            SM["Session manager<br/>+ domain rules"]
            POOL["Worker processes<br/>(YuNet · SFace · MiniFASNet)"]
        end
        ESB["e-Sınav backend"] --> GP["Proctor dashboard"]
    end
    SDK -- "wss /v1/stream<br/>JPEG ↑ hints ↓" --> NGX
    ESB -- "wss /v1/control<br/>commands ↑ events ↓" --> NGX
    NGX --> API --> SM <--> POOL
```

- The **browser** only captures frames. It never decides anything (ADR-0009).
- The **e-Sınav backend** creates sessions, sends the official photo, receives events and shows
  them to the proctor.
- **KisiKontrol** analyses frames and applies the rules.

## 2. Hexagonal architecture (ADR-0003)

```mermaid
flowchart TB
    subgraph Adapters["Adapters - talk to the outside world"]
        A1["api/ - WebSocket + HTTP"]
        A2["vision/ - OpenCV, ONNX Runtime"]
        A3["infra/ - config, protocol, logs, metrics, clock, tokens"]
    end
    subgraph App["app/ - wiring"]
        B1["SessionManager"]
        B2["ExamSession"]
        B3["ProcessPoolInference"]
        B4["FrameInterpreter"]
    end
    subgraph Domain["domain/ - pure business rules (stdlib only)"]
        C1["PersistenceTimer"]
        C2["MonitoringRuleEngine"]
        C3["VerificationTracker"]
        C4["SessionStateMachine"]
        C5["StaticSceneDetector"]
        C6["risk score"]
    end
    Adapters --> App --> Domain
```

**Dependency rule:** arrows point inward. `domain/` imports only the Python standard library —
not numpy, not OpenCV, not even `time`. A nested `ruff.toml` bans those imports, so CI fails
if the rule is broken. Benefits:

- the tolerance logic is tested in milliseconds, without cameras or models;
- time is passed in, so "3 seconds uninterrupted" is tested without waiting;
- the integration tests replace the whole model pool with a scripted one
  (`tests/support/scripted.py`) and still exercise the real WebSocket and session code;
- changing a model means writing a new adapter.

## 3. Code map

```
src/kisikontrol/
├── domain/                 pure rules
│   ├── models.py           FrameAnalysis, Tri (TRUE/FALSE/UNKNOWN), codes, events
│   ├── tolerance.py        PersistenceTimer - time-based tolerance with hysteresis
│   ├── rules.py            MonitoringRuleEngine - five violations + two warnings
│   ├── verification.py     VerificationTracker - K good frames, hints, timeout reason
│   ├── liveness.py         StaticSceneDetector - a frozen face is not alive
│   ├── session.py          state machine as a transition table
│   └── scoring.py          explainable risk score
├── vision/                 pixels and neural networks
│   ├── analyzer.py         JPEG -> FrameObservation (boxes, landmarks, embeddings, spoof prob.)
│   ├── registry.py         model URLs, licences, SHA-256
│   └── worker.py           functions run inside worker processes
├── app/
│   ├── inference.py        process pool, warm-up, restart on crash
│   ├── analysis.py         FrameObservation + thresholds -> domain FrameAnalysis
│   ├── session.py          ExamSession: one exam, frame scheduling, events
│   └── manager.py          session registry, reference photo, ticks, fan-out, resume
├── api/                    /v1/control, /v1/stream, /health, /metrics, /sdk
├── infra/                  config, protocol models, logging, metrics, clock, tokens
├── static/kisikontrol-client.js   browser SDK
└── main.py                 app factory + CLI
src/esinav_demo/            demo e-Sınav (ÖBS, exam page, proctor dashboard)
```

## 4. Responsibilities

| Component | Does | Does not know about |
|---|---|---|
| `PersistenceTimer` | "Has this been true for T seconds, without interruption?" | which violation it is |
| `MonitoringRuleEngine` | maps each frame to the five conditions; detects silent streams on ticks | pixels, models |
| `VerificationTracker` | decides Phase 1, picks the student hint, explains a timeout | pixels, models |
| `FaceAnalyzer` | detection, alignment, embedding, sharpness, yaw, spoof probability | sessions, time |
| `FrameInterpreter` | applies thresholds, calibrates confidence, combines liveness signals | tolerances |
| `ExamSession` | state machine, frame slot, verification/monitoring, events, report, wipe | sockets |
| `SessionManager` | registry, reference photo checks, capacity, ticks, publishing, resume | rules |
| `api/*` | authentication, origin check, schema validation, size and rate limits | rules |

## 5. Session state machine

```mermaid
stateDiagram-v2
    [*] --> CREATED: session.create
    CREATED --> VERIFYING: stream connected
    VERIFYING --> VERIFIED: 3 good frames
    VERIFYING --> VERIFICATION_FAILED: timeout (60 s)
    VERIFICATION_FAILED --> VERIFYING: verification.retry (proctor)
    VERIFIED --> MONITORING: monitoring.start
    VERIFIED --> VERIFYING: stream reconnected
    MONITORING --> VERIFYING: stream reconnected (re-verify)
    VERIFYING --> MONITORING: re-verified
    CREATED --> ENDED
    VERIFYING --> ENDED
    VERIFICATION_FAILED --> ENDED
    VERIFIED --> ENDED
    MONITORING --> ENDED
    ENDED --> [*]
```

The table lives in `domain/session.py` as data; every allowed and every forbidden transition
has a test. Entering `ENDED` publishes `session.report` and wipes all biometric data.

## 6. One frame's journey

```mermaid
flowchart LR
    R["binary WS message"] --> L["size + rate limit<br/>server timestamp t"]
    L --> S["session frame slot<br/>1 in flight + 1 pending"]
    S --> W["worker process<br/>decode · YuNet · SFace · MiniFASNet"]
    W --> O["FrameObservation<br/>(no pixels)"]
    O --> I["FrameInterpreter<br/>thresholds, confidence, liveness"]
    I --> A["domain FrameAnalysis"]
    A --> V{"state"}
    V -- VERIFYING --> VT["VerificationTracker"]
    V -- MONITORING --> RE["MonitoringRuleEngine"]
    VT --> OUT["events -> control channel<br/>hints + overlay -> browser"]
    RE --> OUT
```

Only the JPEG bytes travel to the worker; only numbers come back. The domain never sees pixels.

## 7. Tolerance algorithm (ADR-0007)

Each condition maps a frame to `TRUE`, `FALSE` or `UNKNOWN`:

| Violation | TRUE when | UNKNOWN when | Start tolerance |
|---|---|---|---|
| `USER_MISSING` | no face in a lit frame | frame too dark | 3 s |
| `MULTIPLE_FACES` | ≥ 2 faces | dark frame without faces | 2 s |
| `IDENTITY_MISMATCH` | faces present, none matches | face too small, blurry or turned | 0.5 s, 2 frames |
| `SPOOFING_ATTEMPT` | matched face fails liveness | no usable face | 5 s |
| `STREAM_INTERRUPTED` | no frame for the tolerance (checked every 250 ms) | — | 5 s |

`PersistenceTimer` measures TRUE time with **server timestamps**, so "3 s" stays 3 s if the frame
rate drops. UNKNOWN frames freeze the timer, gaps over 1.5 s are not counted, and an active
violation ends only after `clear_after_s` of FALSE (hysteresis: one good frame does not end
and immediately restart it).

## 8. Concurrency and scaling

```mermaid
sequenceDiagram
    participant WS as stream socket (asyncio)
    participant S as ExamSession
    participant P as worker pool
    WS->>S: frame(t, jpeg)
    alt nothing in flight
        S->>P: analyse
    else a frame is in flight
        S->>S: replace the pending frame (count a drop)
    end
    P-->>S: observation
    S->>S: rules -> events
    opt pending frame
        S->>P: analyse pending
    end
```

- **Why processes?** Python's GIL lets one thread run Python at a time. One worker process per
  core analyses different students in parallel; each loads the models once and runs
  OpenCV/ONNX with one thread. Start method `spawn` behaves the same on Windows and Linux.
- **Backpressure:** per session at most one frame in flight and one pending. Queues are bounded
  by the number of sessions; under overload frames are dropped (metric `frames_dropped`) and the
  achieved FPS drops — the server never falls behind real time.
- **Capacity:** cost per frame *c* → `1000 / (2·c)` sessions per core. Measured p50 43 ms, p95
  80 ms (`tools/benchmark.py`). See [`08-capacity-plan.md`](08-capacity-plan.md).
- **Horizontal scaling (v2, ADR-0011):** `session.created.stream_url` can point at any node, so
  browsers need no sticky load balancing; a thin gateway can spread `session.create` over nodes
  without changing the protocol.

## 9. Error handling

| Failure | Behaviour |
|---|---|
| Undecodable frame | dropped, `FRAME_REJECTED` to the browser, other frames continue |
| Worker crash | pool restarted, frames meanwhile count as UNKNOWN, metric incremented |
| Exception in one session | logged; only that session is affected |
| Browser disconnects | `stream.status`, `STREAM_INTERRUPTED` after 5 s; reconnect with the same token re-verifies |
| e-Sınav backend disconnects | sessions continue; events buffered per session; `control.resume` |
| Slow control client | its queue overflows → connection closed (1013) → reconnect + resume |

**Fail-safe:** uncertainty never yields "verified", and never yields a violation either —
dark rooms and silent streams are reported as what they are.

## 10. Configuration

`config/default.toml` (production template) and `config/demo.toml`. Code defaults are in
`infra/config.py`; any value can be overridden with `KISIKONTROL__SECTION__KEY`. The API key
comes only from the environment. Unknown keys and unknown violation codes are rejected at
start-up.

## 11. Technology

| Area | Choice | Why |
|---|---|---|
| Language | Python ≥ 3.11 | ecosystem; heavy lifting in C++ (OpenCV/ONNX) — ADR-0002 |
| Web | FastAPI / Starlette + uvicorn | asyncio WebSockets and HTTP in one app |
| Vision | OpenCV YuNet + SFace, MiniFASNet on ONNX Runtime | licences, CPU speed — ADR-0004/0005 |
| Validation | pydantic v2 | protocol models + JSON Schema |
| Logging / metrics | structlog, prometheus-client | JSON logs with redaction, monitoring |
| SDK | plain ES module with `// @ts-check` | nothing to build or install |
| Tests | pytest, hypothesis, Playwright | unit → contract → integration → real browser |
| Quality | ruff, mypy --strict, pre-commit, GitHub Actions | |
| Deployment | Docker | ADR-0009 |

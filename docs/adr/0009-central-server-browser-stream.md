# ADR-0009: Central analysis server, browser streams frames

- **Status:** Accepted
- **Date:** 2026-10-22
- **Supersedes:** ADR-0008

## Context
Students take the exam in a browser on their own laptops; nothing is installed; laptops may
be low-end; proctors monitor centrally (V-01, V-07, V-12). Where should faces be analysed?

| Option | Pros | Cons |
|---|---|---|
| A. In the browser (WASM) | images never leave the laptop; no server load | **the student controls that code** and can fake "all good"; slow laptops miss 2 FPS |
| **B. Browser captures, server analyses** | decisions cannot be manipulated; tiny client; one place to update and measure | frames cross the network; server must scale |
| C. Hybrid | instant feedback + security | two model stacks, double complexity |

The basic security rule of an exam system is **never trust the client**.

## Decision
Option B, with two channels:
- **Control** `/v1/control` — e-Sınav backend ↔ KisiKontrol, API key; creates sessions, sends
  the official photo, receives every state and violation event; many sessions per connection.
- **Stream** `/v1/stream` — browser ↔ KisiKontrol, one-session token; JPEG frames up, hints
  and face overlay down.
- **SDK** `kisikontrol-client.js` served by KisiKontrol, embedded in the exam page.

Consequences for security: the official photo never comes from the browser; violations never go
to the browser; server timestamps only; cutting the stream is itself a violation.

Server: FastAPI/uvicorn (asyncio) + a `ProcessPoolExecutor` of model workers (`spawn`), one
per core; per-session backpressure. TLS at the reverse proxy. Docker deployment.

## Consequences
- **Positive:** works on minimum-spec laptops; tamper-resistant decisions; central monitoring.
- **Negative:** biometric data crosses the network (TLS; KVKK notice by BİDB); capacity
  planning needed (ADR-0011, `08-capacity-plan.md`).
- **Residual risk:** a virtual camera replaying a video cannot be fully prevented client-side;
  liveness and identity matching partly cover it.

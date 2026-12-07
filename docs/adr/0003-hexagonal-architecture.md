# ADR-0003: Hexagonal (ports and adapters) architecture

- **Status:** Accepted
- **Date:** 2026-10-22

## Context
Two kinds of risk: **business-rule risk** (wrong tolerance logic means unfair alerts) and
**technology risk** (models and liveness methods may change). If rules depended directly on
OpenCV, every test would need cameras and models, and model changes would leak into rules.

## Decision
Three rings:
- `domain/` — pure business rules, **standard library only**, no clock (time is a parameter);
- `vision/`, `infra/`, `api/` — adapters to the outside world;
- `app/` — wiring, with manual dependency injection (no DI framework).

A nested `src/kisikontrol/domain/ruff.toml` bans `cv2`, `numpy`, `onnxruntime`, `fastapi`,
`starlette`, `websockets`, `pydantic` and `time` inside `domain/`; CI enforces it.

## Alternatives considered
| Option | Pros | Cons |
|---|---|---|
| One script | quick start | untestable — this was prototype v0 |
| Classic layers | familiar | business layer usually depends on infrastructure |
| **Hexagonal** | isolated rules, fast tests, swappable adapters | a few more files |

## Consequences
- **Positive:** 100+ domain tests run in under a second; integration tests swap the model pool
  for a scripted one and still exercise the real WebSocket and session code.
- **Negative:** some indirection; kept small by abstracting only what really varies.

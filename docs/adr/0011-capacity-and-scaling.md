# ADR-0011: Capacity target and scaling strategy

- **Status:** Accepted for v1; to be revisited after the M6 load test
- **Date:** 2026-10-22 (measurements added 2026-12-07)

## Context
Peak concurrency and hardware are unknown (V-15, V-20). ESTÜ has ≈ 15,000 students. Measured
cost per frame: p50 43 ms, p95 80 ms on one vCPU → roughly 4–6 sessions per core at 60 % load.

Vertical scaling (more cores on one VM) is simple but bounded; horizontal scaling (more nodes)
is unbounded but needs session placement. Building horizontal scaling now would add complexity
for a need that does not exist yet (YAGNI) — but the protocol must allow it later.

## Decision
1. **v1 target: profile P2 — 300 concurrent students on one node.**
2. Vertical scaling fully supported: `workers.count` = cores − 1 by default.
3. Horizontal scaling kept possible, not built: the session's `stream_url` can point to any
   node; a thin gateway can later distribute `session.create`. No shared state (Redis) in v1.
4. Graceful degradation: `limits.max_sessions` → `CAPACITY_EXCEEDED` for new sessions; frames
   are dropped under load instead of queued; `stream.config` can lower the frame rate.
5. GPU inference for P3 is a separate decision after M6.

## Consequences
- **Positive:** simple v1; BİDB can size hardware from measured numbers; clear growth path.
- **Negative:** more than ~300 concurrent students needs the v2 gateway or more hardware.

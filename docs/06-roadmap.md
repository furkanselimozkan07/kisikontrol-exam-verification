# 06 — Roadmap

> **Why this document exists.** Big work is split into milestones that each produce something
> that runs and can be shown. Risky unknowns (are the models good enough? how expensive is a
> frame?) are measured first.

| | Milestone | Status |
|---|---|---|
| M0 | Foundation: repo, tooling, CI | ✅ done (2026-12-07) |
| M1 | Spike: models, quality, cost | ✅ done — models chosen, cost measured |
| M2 | Domain core | ✅ done — 100+ unit tests incl. properties |
| M3 | Vision adapters + worker pool | ✅ done |
| M4 | Server: control + stream channels | ✅ done |
| M5 | Browser SDK + demo e-Sınav ⭐ first BİDB demo | ✅ done — E2E in a real browser |
| M6 | Scenario recordings, calibration, capacity report | ⏭ next |
| M7 | Hardening, security review, deployment | ◻ |
| M8 | Integration with the real e-Sınav, acceptance | ◻ waits for the e-Sınav team |

## Done (v1.0.0-rc1)
- Two-channel protocol with schema, contract tests and resume.
- Verification against the official photo with liveness; enrollment fallback.
- Five violations + two warnings with time-based tolerance; re-verification after reconnect.
- Process-pool inference with backpressure; health and metrics.
- Browser SDK; demo ÖBS, student exam flow, proctor dashboard, reports.
- Docker image, CI, documentation, ADRs.

## M6 — Scenarios, calibration, capacity (next, 1–2 weeks)
- [ ] Record S01–S19 with volunteers (written consent; recordings outside git).
- [ ] `tools/evaluate.py`: ROC, FAR/FRR, refit calibration `k`, `c0`.
- [ ] Tune `min_brightness`, `min_face_sharpness`, `static_max_motion`, `spoof_threshold`
      on real webcams in real rooms.
- [ ] `tools/loadtest.py`: N simulated students; sessions per vCPU; bandwidth.
- [ ] Update `08-capacity-plan.md` and send the report to BİDB (V-15, V-20).

**Learning goals:** ROC curves, threshold selection, experiment design, honest reporting.

## M7 — Hardening and deployment (1 week)
- [ ] 8-hour soak test (memory), worker-crash drill.
- [ ] Security review: token guessing, cross-session access, message fuzzing, dependency audit.
- [ ] nginx example with TLS and request-body logging disabled for WebSockets.
- [ ] Operations runbook; release `v1.0.0`.

## M8 — BİDB integration
- [ ] e-Sınav backend uses the control channel (`docs/integration-guide.md`).
- [ ] Exam page embeds the SDK; proctor UI consumes events.
- [ ] Acceptance test on BİDB infrastructure.

## Risks

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Server capacity for large exams | medium | high | measured cost; detection at 320×240 and liveness at 1 FPS as levers; v2 gateway |
| Student upload bandwidth | medium | high | 640×480 JPEG q0.75 ≈ 0.5 Mbit/s; adjustable at runtime via `stream.config` |
| Old official photos → false rejections | medium | high | photo quality check; calibration on real photos; enrollment fallback with proctor visibility |
| Passive liveness misses a good screen attack | medium | medium | two independent signals; transparent reporting; proctor live view (if approved) |
| Background tabs throttle capture | medium | medium | worker-based ticker in the SDK; PAGE_HIDDEN reported |
| e-Sınav integration delayed | high | low | contract-first; demo e-Sınav proves the API |

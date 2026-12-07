# 05 — Test strategy

> **Why this document exists.** "Seems to work" is not "proven to work". An unfair
> `IDENTITY_MISMATCH` can damage a student's exam; a missed violation makes the system
> pointless. This document says what we test, at which level, with which tool, and when.

## 1. Test pyramid

```mermaid
flowchart TB
    U["Acceptance with BİDB (manual)"]
    K["Capacity / load (tools/loadtest - M6)"]
    E["E2E: real Chromium + fake webcam video + real models"]
    I["Integration: real app, scripted models, manual clock"]
    A["Adapters: real models on public-domain faces"]
    C["Contract: protocol document <-> code"]
    UN["Unit: domain rules, config, protocol, tokens"]
    U --- K --- E --- I --- A --- C --- UN
```

Fast layers run on every commit; slow layers run in CI on pull requests or before releases.

| Layer | Where | Count today | Runtime | Needs |
|---|---|---|---|---|
| Unit | `tests/unit` | ~120 | < 1 s | nothing |
| Contract | `tests/contract` | 26 | < 1 s | nothing |
| Adapters | `tests/adapters` | 12 | ~4 s | models + assets |
| Integration | `tests/integration` | ~40 | ~4 s | nothing |
| E2E | `tests/e2e` | 1 full journey | ~60 s | models + assets + Chromium |

```bash
uv run pytest                      # everything available
uv run pytest tests/unit -q        # domain only
uv run pytest -m "not e2e"         # skip the browser test
```

Tests that need models or test images are skipped with a clear message if those are missing
(`tools/download_models.py`, `tools/fetch_test_assets.py`).

## 2. Layers

### 2.1 Unit (`tests/unit`)
Domain rules with hand-built `FrameAnalysis` sequences and explicit timestamps.
- Pencil drop (absent 2.5 s) → no `USER_MISSING`; absent exactly 3.0 s → raised at 3.0 s.
- A 10 s absence → one `started`, one `ended` with the right duration.
- UNKNOWN freezes the timer; gaps over `max_gap_s` are not counted; hysteresis.
- One noisy "live" frame inside a photo attack does not reset `SPOOFING_ATTEMPT`.
- Every allowed and every forbidden state transition (table-driven).
- **Property-based (hypothesis):** for any random TRUE/FALSE/UNKNOWN sequence, a violation
  never starts without enough uninterrupted TRUE time, and starts/ends alternate.
- Config precedence, env parsing, rejection of unknown keys; protocol parsing errors;
  token entropy; log redaction.

### 2.2 Contract (`tests/contract`)
Every JSON example in `04-protocol.md` is parsed with the real models, documented fields
must exist in the code, every message type and error code must be documented, and the
committed JSON Schema must equal the generated one. The document cannot drift from the code.

### 2.3 Adapters (`tests/adapters`)
Real YuNet, SFace and MiniFASNet on **public-domain NASA portraits** (never real students),
turned into webcam-like 640×480 frames:
- one face with landmarks and a unit-length embedding; four faces in a group photo; no face
  in a dark frame; garbage bytes rejected; large images downscaled;
- same person (two different portraits) cosine > 0.6, different people < 0.3, also after
  heavy JPEG compression and movement;
- with two people visible, the matching one is chosen as the examinee;
- identical repeated frames are flagged as a frozen image (liveness).

### 2.4 Integration (`tests/integration`)
The real FastAPI app with a **scripted model pool** (`tests/support/scripted.py`: frames are
tiny JSON scene descriptions) and a **manual clock**. Real WebSockets, sessions and rules run
unchanged — the hexagonal architecture makes this possible.
- happy path to report; every violation type; dark room in verification; photo cannot verify;
  wrong person cannot verify; enrollment mode; stream loss → `STREAM_INTERRUPTED` →
  re-verification; replaced connections; idle expiry; heartbeat; isolation between sessions;
- security: API key, origin, invalid token, malformed messages, wrong state, reference photo
  checks, duplicate candidate, capacity limit, oversized frames, flooding, resume and lost
  events, snapshot on/off, biometric wipe, **logs contain no token, key or image**.

### 2.5 E2E (`tests/e2e`)
Chromium plays a generated Y4M video as its webcam (`fake_camera.py`: person A → empty room
→ two people). Both servers run as real processes with real models. The test registers a
student with an official photo from a *different* portrait, goes through system check,
consent, verification and the exam, and asserts that the proctor dashboard shows
`USER_MISSING` and `MULTIPLE_FACES`, that messages and the live view work and that the
report lists the violations. Screenshots go to `test-results/e2e/`.

### 2.6 Scenario catalogue (M6, real recordings with consent)
Recorded videos stay outside git. Each has an expected event timeline (± tolerance).

| ID | Scenario | Expected |
|---|---|---|
| S01 | Normal session, 3 min | VERIFIED, no violations |
| S02 | Pencil drop, 2 s | nothing |
| S03 | Leaves for 10 s | USER_MISSING at ~3 s, ends on return |
| S04 | Someone walks past, 1 s | nothing |
| S05 | Someone sits next to the student, 4 s | MULTIPLE_FACES at ~2 s |
| S06 | Another person takes the seat | IDENTITY_MISMATCH at ~0.5 s |
| S07 | Printed photo held up, 10 s | SPOOFING_ATTEMPT at ~5 s |
| S08 | Photo/video on a phone screen | SPOOFING_ATTEMPT |
| S09 | Verification in a dark room | LOW_LIGHT, VERIFIED after the light is on |
| S10 | Light goes off during the exam | LOW_LIGHT, no unfair IDENTITY_MISMATCH |
| S11 | Glasses, cap, new haircut | verification succeeds |
| S12 | Writing on paper, head down | nothing (or USER_MISSING only if the face vanishes > 3 s) |
| S13 | Camera unplugged | CAMERA_ENDED, STREAM_INTERRUPTED |
| S14 | Verification attempt with a photo | never VERIFIED |
| S15 | Wi-Fi drops for 8 s | STREAM_INTERRUPTED → re-verification → MONITORING |
| S16 | Page reload | same token, re-verification |
| S17 | No official photo | ENROLLED |
| S18 | Old, low-quality official photo | REFERENCE_INVALID or calibrated verification |
| S19 | 2-core, 4 GB laptop | SDK CPU ≤ 5 %, steady 2 FPS |

Already automated: S01–S07 (scripted), S14 (scripted), S15–S17 (scripted), S03 + S05 (E2E, real models).

### 2.7 Accuracy and capacity (M6)
- ROC on genuine/impostor pairs, FAR/FRR at the chosen threshold, refit of the confidence
  calibration; APCER/BPCER for liveness (ISO/IEC 30107-3 terms).
- `tools/benchmark.py` per-frame cost; load test with N simulated students; 8-hour soak.

## 3. Quality gates (every pull request)
1. `ruff check`, `ruff format --check`, `mypy --strict` clean.
2. Unit, contract and integration tests pass on Ubuntu and Windows; adapter + E2E on Ubuntu.
3. Schema file up to date.
4. Domain coverage ≥ 90 %.
5. PR checklist completed (`07-development-process.md`).

## 4. Bug life cycle
1. Issue with reproduction steps.
2. **First a failing test** that reproduces the bug (regression test).
3. Fix, test turns green.
4. Commit references the issue (`fix(rules): … (#12)`).

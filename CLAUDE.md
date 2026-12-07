# CLAUDE.md — KisiKontrol

Instructions for Claude Code in this repository. Read this first in every session.

## What this project is
KisiKontrol is a **central server** for ESTÜ BİDB's web-based exam system (e-Sınav). Students
take exams on their own laptops in a browser; nothing is installed on their machines (ADR-0009).

- **Control channel** `/v1/control` — the e-Sınav **backend** (trusted, API key) creates sessions,
  sends the official photo, receives state, verification and violation events.
- **Stream channel** `/v1/stream` — the student's **browser** (untrusted, one-session token)
  sends 640×480 JPEG frames at 2 FPS and receives guidance hints and a face overlay.
- **SDK** `src/kisikontrol/static/kisikontrol-client.js`, served at `/sdk/kisikontrol-client.js`.
- **Demo e-Sınav** `src/esinav_demo/` — mock ÖBS, student exam page, proctor dashboard. Demo only.

Phase 1: verify the live face against the official photo (`OFFICIAL_PHOTO`, default) or build a
template (`ENROLLMENT_ONLY`), with liveness. Phase 2: monitor with time-based tolerances —
`USER_MISSING` 3 s, `MULTIPLE_FACES` 2 s, `IDENTITY_MISMATCH` 0.5 s, `SPOOFING_ATTEMPT` 5 s,
`STREAM_INTERRUPTED` 5 s; warnings `LOW_LIGHT`, `LOOKING_AWAY`. KisiKontrol only **reports**;
it never ends an exam on its own.

Read the relevant document before changing behaviour:
`docs/01-requirements.md` (IDs like `FR-MON-03`) · `docs/02-open-questions.md` ·
`docs/03-architecture.md` · `docs/04-protocol.md` · `docs/05-test-strategy.md` ·
`docs/06-roadmap.md` · `docs/07-development-process.md` · `docs/08-capacity-plan.md` ·
`docs/adr/` (never contradict an accepted ADR — propose a new one).

## Teaching mode
The developer, Selim, is a computer engineering student learning professional software
development end to end through this project.
- Talk to Selim in **Turkish** (he writes informally, mixed Turkish/English), keep answers short
  and answer his latest question first. Code, identifiers, docstrings, commit messages and `docs/`
  are **English**. `README.md` and `docs/teknik-rapor.md` are **Turkish** (the users are at
  ESTÜ); keep `README.en.md` in sync with `README.md`. User-facing demo UI text is **Turkish**.
- Present a short plan (files, tests, why) and wait for approval before implementing.
- After each meaningful step add a 1–3 sentence **"Neden?"** naming the concept
  (dependency injection, hysteresis, backpressure, ...) so he can look it up.
- Small, reviewable steps and commits. Never batch unrelated changes.
- If a request conflicts with the docs or an ADR, say so and explain the trade-off.

## Commands
```bash
uv sync                                    # install (creates .venv)
uv run python tools/download_models.py     # models -> models/ (SHA-256 verified)
uv run python tools/fetch_test_assets.py   # public-domain test portraits -> tests/assets/
uv run kisikontrol-demo                    # KisiKontrol :8080 + demo e-Sınav :8000
uv run pytest                              # all tests (E2E needs Chromium: uv run playwright install chromium)
uv run pytest -m "not e2e" -q              # fast suite
uv run ruff check . && uv run ruff format --check . && uv run mypy
uv run python tools/export_schema.py       # after any protocol change
uv run python tools/benchmark.py           # per-frame cost on this machine
KISIKONTROL__SERVER__CONTROL_API_KEY=... uv run kisikontrol-server --config config/default.toml
```

## Architecture rules (ADR-0003)
- `src/kisikontrol/domain/` is pure Python: standard library only, no I/O, no clock — time is a
  parameter. `domain/ruff.toml` bans vision, web, pydantic and `time` imports there.
- `vision/` runs inside worker processes and returns `FrameObservation`s that contain **no pixels**.
- `app/` wires domain, vision and API with manual dependency injection.
- Tolerances use **server receive timestamps**; frame decisions are `Tri` TRUE/FALSE/UNKNOWN;
  UNKNOWN freezes timers; a silent stream is its own violation (ADR-0007).
- Per session at most **one frame in flight and one pending** (backpressure). No unbounded queues.
- One session's failure must never affect other sessions.
- Every threshold, tolerance and limit lives in config (`infra/config.py`, `config/*.toml`).
  Secrets only from environment variables.

## Security and privacy (ADR-0006, ADR-0009) — non-negotiable
- Never trust the browser: the official photo comes only via the control channel; violations go
  only to the control channel; decisions and timestamps are made on the server.
- Never write frames, face crops, photos or embeddings to disk, logs, metrics or third parties.
  Never log stream tokens or API keys (`infra/logging.py` redacts; a test enforces it).
- Wipe official embedding, template and frame slots when a session ends.
- Real people's images never enter the repo. Tests use public-domain portraits fetched by
  `tools/fetch_test_assets.py` into the git-ignored `tests/assets/`.
- The proctor snapshot (ADR-0012) stays disabled by default.

## Conventions
- Python ≥ 3.11, full type hints, `mypy --strict` clean. Frozen dataclasses in `domain/`;
  pydantic only in `infra/protocol.py` and `infra/config.py`.
- `structlog` for logging (bind `session_id`); never `print` in `src/kisikontrol/`.
- Specific exceptions; never swallow exceptions silently.
- Tests are named by behaviour and reference requirement IDs where useful.
- Keep `docs/04-protocol.md`, `infra/protocol.py` and `docs/schema/protocol-v1.json` in sync —
  contract tests validate every JSON example in the document.

## Workflow (docs/07-development-process.md)
- One issue per task; branch `feat/<issue>-<slug>`; Conventional Commits; PR with checklist.
- **Never add Claude co-author or attribution lines to commit messages.**
- Domain code is test-first. Architecture, model, protocol or privacy changes need an ADR first.
- End of session: update `docs/devlog/YYYY-MM-DD.md` and draft the PR description.

## Do not
- Add dependencies without explaining why.
- Commit model files, videos, `tests/assets/` or any real face image.
- Make KisiKontrol cancel exams or make grading decisions.

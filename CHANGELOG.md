# Changelog

All notable changes are documented here ([Keep a Changelog](https://keepachangelog.com/),
[SemVer](https://semver.org/)).

## [Unreleased]
### Added
- Turkish technical report for BİDB: `docs/teknik-rapor.md`.

### Changed
- `README.md` is now Turkish; the English version moved to `README.en.md`. Test count and
  warnings brought up to date.

## [1.0.0-rc1] — 2026-12-07
### Added
- Central KisiKontrol server: control channel (API key) and stream channel (session token),
  protocol v1 with JSON Schema, event sequence numbers and `control.resume`.
- Identity verification against the official photo (YuNet + SFace) with two-signal liveness
  (MiniFASNet + frozen-scene detection); enrollment fallback.
- Monitoring with time-based tolerances: USER_MISSING, MULTIPLE_FACES, IDENTITY_MISMATCH,
  SPOOFING_ATTEMPT, STREAM_INTERRUPTED; warnings LOW_LIGHT, LOOKING_AWAY; risk score; report.
- Re-verification after reconnects; capacity limit; size and rate limits; origin check.
- Process-pool inference with per-session backpressure; `/health`, `/metrics`.
- Browser SDK `kisikontrol-client.js`.
- Demo e-Sınav: ÖBS registry, student exam flow, proctor dashboard, session report.
- Tools: model download with SHA-256, test assets, schema export, benchmark.
- Tests: unit (incl. property-based), contract, adapters, integration, browser E2E.
- Docker image, CI, documentation and ADR-0001…0012.

### Changed
- Prototype v0 (Haar + LBP desktop script) archived in `legacy/prototype-v0`.

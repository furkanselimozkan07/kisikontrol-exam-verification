# KisiKontrol

[Türkçe](README.md) · **English**

**Identity verification and real-time exam monitoring for ESTÜ's web-based e-Sınav.**
Developed for Eskişehir Technical University's IT Department (BİDB).

> Public repository, open for BİDB's review and the e-Sınav integration. It contains no real
> person's image, no model files and no secrets.

Students take the exam on their own laptops in a browser. A small script in the exam page sends
two camera frames per second to the KisiKontrol server, which

1. **verifies** that the person is the registered student by comparing the live face with the
   official registry photo, with liveness detection so a printed photo or a phone screen cannot pass;
2. **monitors** the exam and tells the proctor, with tolerances so a dropped pencil does not
   raise an alarm, when:

| Violation | Meaning | Start tolerance |
|---|---|---|
| `USER_MISSING` | no face in the camera | 3 s |
| `MULTIPLE_FACES` | a second person is visible | 2 s |
| `IDENTITY_MISMATCH` | the person does not match the registered student | 0.5 s |
| `SPOOFING_ATTEMPT` | a photo or a screen is held up | 5 s |
| `STREAM_INTERRUPTED` | the camera stream stopped | 5 s |

Warnings (not violations): `LOW_LIGHT` (room too dark) and `LOOKING_AWAY` (looking away for a long time).

KisiKontrol only reports; **the proctor always decides**. **No image is ever stored.**

```
Student browser ──JPEG 2/s──▶ KisiKontrol server ◀──sessions / events──▶ e-Sınav backend ──▶ Proctor
   (SDK, untrusted)           (models + rules)        (trusted, API key)
```

## Run the demo (Windows, macOS or Linux)

Requirements: Python ≥ 3.11, [uv](https://docs.astral.sh/uv/), a webcam, Chrome/Edge/Firefox.

```bash
git clone https://github.com/furkanselimozkan07/kisikontrol-exam-verification.git
cd kisikontrol-exam-verification
uv sync
uv run python tools/download_models.py     # ~42 MB, SHA-256 verified
uv run kisikontrol-demo                    # opens http://localhost:8000
```

Then follow [`docs/demo-guide.md`](docs/demo-guide.md): register a student with a photo
(ÖBS page), open the proctor dashboard in one window and take the exam as the student in another.

## What is in the box

| Part | Where |
|---|---|
| Server (FastAPI, WebSocket control + stream channels, worker pool) | `src/kisikontrol/` |
| Business rules (pure Python, no I/O) | `src/kisikontrol/domain/` |
| Browser SDK (no build step) | `src/kisikontrol/static/kisikontrol-client.js` |
| Demo e-Sınav: ÖBS registry, student exam flow, proctor dashboard, reports | `src/esinav_demo/` |
| Tests: unit, contract, adapters (real models), integration, E2E in Chromium | `tests/` |
| Tools: model download, test assets, schema export, benchmark | `tools/` |

## Quality

- 205 automated tests (90 % line coverage, domain 94–100 %): property-based tests for the tolerance logic, contract tests that keep
  the protocol document and code in sync, real-model tests on public-domain faces, and a full
  browser journey with a fake webcam video.
- `ruff`, `mypy --strict`, GitHub Actions on Ubuntu and Windows.
- Measured cost: **43 ms per frame (p50)** on one CPU core → see the capacity plan.

```bash
uv run pytest -m "not e2e"      # fast suite
uv run pytest                   # everything, incl. the browser test
```

## Documentation

| Document | Content |
|---|---|
| [Technical report (Turkish)](docs/teknik-rapor.md) | the whole project in one document, for BİDB |
| [Requirements (SRS)](docs/01-requirements.md) | what the system must do, with traceability to tests |
| [Open questions](docs/02-open-questions.md) | assumptions and BİDB's answers |
| [Architecture](docs/03-architecture.md) | components, state machine, tolerance algorithm, scaling |
| [Protocol v1](docs/04-protocol.md) · [schema](docs/schema/protocol-v1.json) | the contract with e-Sınav |
| [Test strategy](docs/05-test-strategy.md) | how correctness is proven |
| [Roadmap](docs/06-roadmap.md) | milestones and risks |
| [Development process](docs/07-development-process.md) | git flow, definition of done, working with Claude |
| [Capacity plan](docs/08-capacity-plan.md) | measured cost, hardware for 100 / 300 / 1000 students |
| [Integration guide](docs/integration-guide.md) | for the e-Sınav team |
| [Deployment](docs/deployment.md) | Docker, nginx, configuration |
| [Decisions (ADR)](docs/adr/) | why it is built this way |
| [Devlog](docs/devlog/) | day-by-day notes |

## Models and licences

| Model | Purpose | Licence |
|---|---|---|
| YuNet (OpenCV Zoo) | face detection + landmarks | MIT |
| SFace (OpenCV Zoo) | face embedding | Apache-2.0 |
| MiniFASNet V2 / V1SE (Silent-Face-Anti-Spoofing) | liveness | Apache-2.0 |

The first prototype (Haar cascade + LBP, October 2026) is archived in
[`legacy/prototype-v0`](legacy/prototype-v0/NOTES.md).

## Author
Furkan Selim Özkan — Computer Engineering, Eskişehir Technical University

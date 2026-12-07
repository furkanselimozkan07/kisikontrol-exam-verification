# ADR-0002: Python and a modern tool chain

- **Status:** Accepted (amended 2026-10-22 and 2026-12-07)
- **Date:** 2026-10-22

## Context
Image analysis and neural-network inference, one developer, delivery to BİDB. Code must be
readable, testable and easy to set up (NFR-MNT).

## Decision
- Python **≥ 3.11** (developed on 3.13), managed with **uv** (`pyproject.toml` + `uv.lock`).
- **ruff** (lint + format), **mypy --strict**, **pytest** (+ pytest-asyncio, hypothesis, pytest-timeout),
  **pre-commit**, **GitHub Actions**.
- Server deployment as a **Docker** image (after ADR-0009; PyInstaller was dropped).
- Browser SDK as a **plain ES module** with `// @ts-check` and JSDoc types: no build step and no
  Node.js needed to run or embed it. (The earlier plan was TypeScript + esbuild; a build step
  added cost without benefit for a ~300-line module.)

## Alternatives considered
| Option | Pros | Cons |
|---|---|---|
| **Python** | OpenCV/ONNX ecosystem, fast development | packaging needs care |
| C++ | speed, single binary | slow to develop and test |
| C# / .NET | Windows-native | smaller vision ecosystem |
| pip + venv | standard | no lock file, slow |

## Consequences
- **Positive:** fast iteration; heavy work runs in C++ inside OpenCV/ONNX Runtime anyway.
- **Negative:** Python GIL → parallelism through processes (ADR-0009).

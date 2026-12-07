# ADR-0004: Face detection and recognition models

- **Status:** Accepted (2026-12-07; calibration to be refit in M6)
- **Date:** 2026-10-22

## Context
- Server cost per frame decides capacity (NFR-PERF-03, ADR-0011).
- Accuracy (NFR-ACC-01) on 640×480 JPEG frames.
- **Licence:** an institutional system cannot use research-only weights.

Licence check: OpenCV Zoo **YuNet** (MIT) and **SFace** (Apache-2.0) are permissive and
built into OpenCV (`FaceDetectorYN`, `FaceRecognizerSF`). InsightFace's pretrained models are
for non-commercial research only. dlib is slower and less accurate.

## Decision
YuNet for detection + 5 landmarks, SFace for 128-d embeddings. Models are downloaded and
SHA-256-verified by `tools/download_models.py` (pinned in `vision/registry.py`), never committed.

**Confidence calibration.** SFace yields cosine similarity. BİDB asked for "85 %"; we map
cosine to a 0–1 confidence with a logistic curve `1 / (1 + exp(-k (cos - c0)))`. Provisional
`k = 12`, `c0 = 0.2184` map SFace's published same-identity threshold 0.363 to 0.85. M6 refits
`k, c0` on real genuine/impostor pairs.

## Measurements (2026-12-07)
- Same person, two different portraits: cosine 0.77–0.92; different people: < 0.26.
- After JPEG q40 and movement: same person still > 0.55.
- Cost: detection 16 ms + embedding 18 ms (p50, one core).

## Alternatives considered
| Option | Pros | Cons |
|---|---|---|
| **YuNet + SFace** | permissive licences, in OpenCV, fast on CPU | below ArcFace-R100 accuracy |
| InsightFace buffalo_l | very accurate | research-only weights |
| dlib | simple API | hard to install on Windows, slower, less accurate |

## Consequences
- **Positive:** no licence risk; one dependency; landmarks give alignment, head yaw and the
  liveness crop for free.
- **Negative:** accuracy must be validated on real student photos (old official photos!).

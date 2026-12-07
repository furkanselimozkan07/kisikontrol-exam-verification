# ADR-0010: Official photo for identity, session template for monitoring

- **Status:** Accepted (V-06 answered 2026-10-22)
- **Date:** 2026-10-22

## Context
Two readings existed: compare with "the photo in the system" (official registry photo), or with
a selfie taken at exam start. They guarantee different things:

| Approach | Guarantees | Does not guarantee |
|---|---|---|
| Official photo | the person **is the registered student** | — |
| Exam-start selfie only | the person **does not change** during the exam | that the right person started |

Official photos are often years old and taken with another camera; comparing every exam frame
with them would raise false `IDENTITY_MISMATCH` alerts.

## Decision
Two-stage reference, mode per session:
- **OFFICIAL_PHOTO (default):** Phase 1 matches the live face with the official photo
  (calibrated confidence ≥ 0.85, liveness, 3 consecutive frames). The embeddings of those
  frames are averaged into a **session template** (same day, same camera, same light).
  Phase 2 matches against the template **and** the official photo (best of both).
- **ENROLLMENT_ONLY (fallback):** no official photo; 3 good live frames build the template and
  the result is `ENROLLED`, never `VERIFIED`, so the proctor sees that no identity check against
  a record happened.

Templates live only in memory (ADR-0006). The exam-start image is not sent to e-Sınav.

## Consequences
- **Positive:** real identity verification plus stable monitoring; still works without a photo.
- **Negative:** two modes to test (both are covered by integration tests).

# ADR-0006: Never store face images or biometric templates

- **Status:** Accepted (confirmed by BİDB, V-08)
- **Date:** 2026-10-22

## Context
Facial images and embeddings are biometric, special-category personal data under KVKK. Every
stored copy is a leak risk and a legal obligation. The requirements ask for violations to be
*reported*, not evidenced with images.

## Decision
Privacy by design:
- frames are processed in memory and dropped; nothing is written to disk;
- the official photo's embedding and the session template live only in memory and are wiped
  when the session ends;
- no message carries images except the inbound official photo (and the opt-in proctor
  snapshot of ADR-0012);
- logs never contain Base64 data, images, embeddings, tokens or keys — a structlog processor
  redacts them, and `test_logs_never_contain_tokens_or_images` enforces it;
- test images of real students never enter the repository; tests use public-domain portraits
  fetched at test time.

Since ADR-0009 frames travel over TLS from the student's laptop to the university server.
The reverse proxy must not log request bodies for the WebSocket paths (`docs/deployment.md`).

## Consequences
- **Positive:** minimal legal and security exposure; easy to explain.
- **Negative:** no image evidence for appeals; if ever needed, a separate ADR with legal approval.

# Prototype v0 (archived)

The first local prototype of KisiKontrol (October 2026): a single-file desktop script using
Haar cascades for detection and LBP + HSV histograms for identity similarity.

It is kept for history only and is **not** part of the v1 system. v1 replaced it because:

- Haar cascades miss rotated/partially lit faces and give no landmarks.
- LBP/histogram similarity is not an identity model (different people can score high).
- There was no liveness, no network interface, and no tests.

See `docs/adr/` for the decisions behind the v1 design.

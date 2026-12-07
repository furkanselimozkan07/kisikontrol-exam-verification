# ADR-0005: Passive liveness with two independent signals

- **Status:** Accepted (thresholds to be calibrated in M6)
- **Date:** 2026-10-22

## Context
`SPOOFING_ATTEMPT`: a photo or screen held in front of the camera. Only an RGB webcam is
available. Asking the student to blink or turn ("active" liveness) is impossible during an
exam. Single-image anti-spoofing is known to generalise imperfectly, so one signal is not enough.

## Decision
1. **Texture signal — MiniFASNet** (Silent-Face-Anti-Spoofing, Apache-2.0): V2 (crop ×2.7)
   and V1SE (crop ×4.0) on 80×80 BGR crops, softmax averaged; class 1 = live.
   Spoof if `1 - p_live ≥ liveness.spoof_threshold` (0.5).
2. **Temporal signal — frozen scene** (`domain/liveness.py`): over a 3 s window the five
   landmarks of a real person always move a little; a frozen virtual-camera image or a photo
   on a stand does not. Frozen if the mean landmark standard deviation is below 0.4 % of the
   eye distance.

A frame is spoof if **either** signal says so, live only if **both** agree. The 5 s tolerance
and 1.5 s hysteresis smooth out single noisy frames. Liveness is required in verification too:
a photo can never verify. The student is never told that spoofing was suspected (neutral
"hold still" hint).

## Out of scope (residual risk, V-09)
High-quality 3D masks; real-time deepfakes through virtual camera drivers.

## Consequences
- **Positive:** nothing is asked of the student; two signals cover each other's weaknesses.
- **Negative:** passive RGB liveness is not perfect; must be calibrated with real attacks
  (APCER/BPCER) and reported honestly to BİDB.

# ADR-0007: Time-based tolerance and three-valued frame decisions

- **Status:** Accepted
- **Date:** 2026-10-22 (amended 2026-12-07)

## Context
Tolerances are given in seconds ("3 seconds uninterrupted"). The analysis rate targets 2 FPS
but can drop under load. Some frames cannot be judged: too dark, too blurry, face too small or
turned away — calling those an identity mismatch would be unfair.

## Decision
1. **Measure with timestamps, not frame counts.** A condition becomes a violation when its
   accumulated TRUE time reaches the tolerance; optional `min_frames` adds a frame count
   (used for `IDENTITY_MISMATCH`: 0.5 s and 2 frames).
2. **Three-valued logic.** TRUE advances the timer, FALSE (for `clear_after_s`) clears it and
   ends an active violation, **UNKNOWN freezes it** — neither counted nor reset.
3. **Gaps.** An interval longer than `max_frame_gap_s` (1.5 s) is not counted; a silent
   stream is its own violation, `STREAM_INTERRUPTED`, so cutting the stream cannot be used to
   hide.
4. **Episodes.** One `violation.started` and one `violation.ended` per episode.
5. **Server time.** Timestamps are taken when the frame arrives; client clocks are ignored.
6. **"Uninterrupted" with a grace period.** A short FALSE run below `clear_after_s` (1 s, 1.5 s
   for spoofing) does not break a run: detectors are noisy and a single "live" frame inside a
   photo attack must not reset it.

All values are starting points to be calibrated (V-03).

## Alternatives considered
| Option | Pros | Cons |
|---|---|---|
| Frame counter | simplest | "3 s" becomes 6 s when FPS halves |
| Sliding window ratio | robust | does not match "uninterrupted", hard to explain |
| **Timestamps + three values + hysteresis** | faithful, fair, deterministic tests | more state |

## Consequences
- **Positive:** behaviour independent of FPS; tests use explicit times; the "pencil drop" and
  "someone walks past" cases are modelled exactly (property-based tests guard the invariants).
- **Negative:** deliberately producing UNKNOWN frames would freeze timers — therefore darkness
  is reported as `LOW_LIGHT` and stream loss as `STREAM_INTERRUPTED`.

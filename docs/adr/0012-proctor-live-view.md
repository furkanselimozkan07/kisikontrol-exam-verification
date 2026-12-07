# ADR-0012: On-demand proctor live view (disabled by default)

- **Status:** Proposed — needs BİDB / KVKK approval (V-21)
- **Date:** 2026-12-07

## Context
Commercial proctoring systems let a proctor look at a student's camera when an alert fires
("live pop-in"). It helps the human decide (V-05) — e.g. a second face that is a poster on
the wall. It also means a student's image is shown to a person, which is a privacy question.

## Decision
- A control command `session.snapshot.request` returns the **latest frame from memory** as a
  `session.snapshot`. Nothing is stored; the frame is already in memory for analysis.
- It works only if `privacy.allow_proctor_snapshot = true`. **Default: false** (production
  template). The demo enables it to show the experience.
- The request is an explicit proctor action and appears in the session timeline.
- Frames older than 10 s are not served.

## Alternatives considered
| Option | Pros | Cons |
|---|---|---|
| No live view | maximal privacy | proctor must judge blind |
| Continuous video to proctors | complete picture | heavy bandwidth, much more intrusive |
| **On-demand snapshot, off by default** | minimal, auditable, human-triggered | needs approval to enable |

## Consequences
- **Positive:** proctors can verify alerts before acting.
- **Negative:** must be covered by BİDB's KVKK notice before it is enabled.

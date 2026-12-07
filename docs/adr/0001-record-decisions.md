# ADR-0001: Record architecture decisions

- **Status:** Accepted
- **Date:** 2026-10-22

## Context
The project will run for months, be handed to BİDB and maybe maintained by others. Code shows
*what* was done, never *why*. Six months later "why SFace?" must still have an answer.

## Decision
Every significant decision is a short numbered Markdown file in `docs/adr/` (Nygard format).
Accepted ADRs are never rewritten; a changed decision gets a new ADR and the old one is marked
"Superseded". Significant = takes more than a day to undo, affects several modules, or a
stakeholder could ask about it.

## Alternatives considered
| Option | Pros | Cons |
|---|---|---|
| Decisions in the README | simple | history lost, file grows |
| Wiki | easy to edit | not versioned with the code |
| **ADRs in the repo** | versioned and reviewed with the code | needs discipline |

## Consequences
- **Positive:** a newcomer understands the system by reading `docs/adr/`.
- **Negative:** 10–15 minutes per decision.

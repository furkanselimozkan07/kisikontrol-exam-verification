"""Session state machine (docs/03-architecture.md section 6).

The allowed transitions are kept as *data* so the table itself can be tested row by row
and rendered in the documentation.
"""

from __future__ import annotations

from kisikontrol.domain.models import SessionState as S

TRANSITIONS: dict[S, frozenset[S]] = {
    S.CREATED: frozenset({S.VERIFYING, S.ENDED}),
    S.VERIFYING: frozenset({S.VERIFIED, S.VERIFICATION_FAILED, S.MONITORING, S.ENDED}),
    S.VERIFICATION_FAILED: frozenset({S.VERIFYING, S.ENDED}),
    S.VERIFIED: frozenset({S.MONITORING, S.VERIFYING, S.ENDED}),
    S.MONITORING: frozenset({S.VERIFYING, S.ENDED}),
    S.ENDED: frozenset(),
}
"""``VERIFYING -> MONITORING`` is the automatic return after a successful
re-verification; ``VERIFIED -> VERIFYING`` happens when the stream reconnects
before the exam has started."""


class InvalidTransitionError(Exception):
    def __init__(self, current: S, target: S) -> None:
        super().__init__(f"invalid session transition {current} -> {target}")
        self.current = current
        self.target = target


class SessionStateMachine:
    def __init__(self, initial: S = S.CREATED) -> None:
        self._state = initial

    @property
    def state(self) -> S:
        return self._state

    def can(self, target: S) -> bool:
        return target in TRANSITIONS[self._state]

    def transition(self, target: S) -> S:
        """Move to ``target`` and return the previous state."""
        if not self.can(target):
            raise InvalidTransitionError(self._state, target)
        previous, self._state = self._state, target
        return previous

    @property
    def is_terminal(self) -> bool:
        return not TRANSITIONS[self._state]

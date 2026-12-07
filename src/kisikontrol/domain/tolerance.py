"""Time-based tolerance with hysteresis and a three-valued input (ADR-0007).

A :class:`PersistenceTimer` answers one question: *has this condition been true,
without interruption, for at least ``tolerance_s`` seconds?*

Rules
-----
* Time is measured with frame timestamps, never by counting frames, so "3 seconds"
  stays 3 seconds even if the analysis rate drops.
* ``Tri.UNKNOWN`` freezes the timer: the interval is neither counted nor allowed to
  break the run (a dark or blurry frame must not create or hide a violation).
* A gap between frames longer than ``max_gap_s`` is treated like UNKNOWN.
* Hysteresis: the condition must be FALSE for ``clear_after_s`` before an active
  violation ends, so a single good frame cannot end it and immediately restart it.
* ``min_frames`` optionally demands a number of TRUE frames on top of the duration
  (used for ``IDENTITY_MISMATCH`` whose tolerance is close to zero).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from kisikontrol.domain.models import Tri


@dataclass(frozen=True, slots=True)
class Transition:
    kind: Literal["started", "ended"]
    since: float
    """Start of the uninterrupted run (first TRUE frame)."""
    at: float
    """For ``started``: the frame that crossed the tolerance. For ``ended``: the first
    FALSE frame of the clearing run, i.e. when the condition actually stopped."""

    @property
    def duration_s(self) -> float:
        return max(0.0, self.at - self.since)


class PersistenceTimer:
    def __init__(
        self,
        tolerance_s: float,
        *,
        clear_after_s: float = 1.0,
        min_frames: int = 1,
        max_gap_s: float = 1.5,
    ) -> None:
        if tolerance_s < 0 or clear_after_s < 0 or max_gap_s <= 0:
            raise ValueError("durations must be non-negative (max_gap_s > 0)")
        if min_frames < 1:
            raise ValueError("min_frames must be >= 1")
        self.tolerance_s = tolerance_s
        self.clear_after_s = clear_after_s
        self.min_frames = min_frames
        self.max_gap_s = max_gap_s
        self._last_t: float | None = None
        self._last_cond: Tri = Tri.UNKNOWN
        self._reset_run()

    # ------------------------------------------------------------------ state
    def _reset_run(self) -> None:
        self._run_start: float | None = None
        self._accum = 0.0
        self._true_frames = 0
        self._false_start: float | None = None
        self._false_accum = 0.0
        self.active = False

    @property
    def since(self) -> float | None:
        """Start of the current run, if any."""
        return self._run_start

    @property
    def elapsed_s(self) -> float:
        """Accumulated TRUE time of the current run."""
        return self._accum

    # ------------------------------------------------------------------ update
    def update(self, cond: Tri, t: float) -> Transition | None:
        if self._last_t is not None and t < self._last_t:
            raise ValueError("timestamps must be non-decreasing")
        dt = 0.0 if self._last_t is None else t - self._last_t
        contiguous = self._last_t is not None and dt <= self.max_gap_s
        transition: Transition | None = None

        if cond is Tri.TRUE:
            if self._run_start is None:
                self._run_start = t
                self._accum = 0.0
                self._true_frames = 1
            else:
                if self._last_cond is Tri.TRUE and contiguous:
                    self._accum += dt
                self._true_frames += 1
            self._false_start = None
            self._false_accum = 0.0
            if (
                not self.active
                and self._accum >= self.tolerance_s
                and self._true_frames >= self.min_frames
            ):
                self.active = True
                transition = Transition("started", self._run_start, t)

        elif cond is Tri.FALSE and self._run_start is not None:
            if self._false_start is None:
                self._false_start = t
                self._false_accum = 0.0
            elif self._last_cond is Tri.FALSE and contiguous:
                self._false_accum += dt
            if self._false_accum >= self.clear_after_s:
                if self.active:
                    transition = Transition("ended", self._run_start, self._false_start)
                self._reset_run()

        # Tri.UNKNOWN: frozen on purpose.
        self._last_t = t
        self._last_cond = cond
        return transition

    def force_end(self, t: float) -> Transition | None:
        """End the run now (e.g. monitoring stopped). Returns ``ended`` if it was active."""
        transition = None
        if self.active and self._run_start is not None:
            transition = Transition("ended", self._run_start, max(t, self._run_start))
        self._reset_run()
        self._last_t = None
        self._last_cond = Tri.UNKNOWN
        return transition

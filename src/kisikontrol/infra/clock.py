"""Clocks. Decisions use monotonic time; messages show wall-clock time (UTC)."""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta
from typing import Protocol


class Clock(Protocol):
    def now(self) -> float:
        """Monotonic seconds; only differences are meaningful."""

    def to_wall(self, monotonic: float) -> datetime:
        """Convert a monotonic timestamp to an aware UTC datetime."""


class SystemClock:
    def now(self) -> float:
        return time.monotonic()

    def to_wall(self, monotonic: float) -> datetime:
        return datetime.now(UTC) - timedelta(seconds=time.monotonic() - monotonic)


class ManualClock:
    """Deterministic clock for tests and simulations."""

    def __init__(self, start: float = 1000.0, wall_start: datetime | None = None) -> None:
        self._t = start
        self._origin = start
        self._wall_origin = wall_start or datetime(2026, 12, 7, 9, 0, tzinfo=UTC)

    def now(self) -> float:
        return self._t

    def advance(self, seconds: float) -> float:
        if seconds < 0:
            raise ValueError("time cannot go backwards")
        self._t += seconds
        return self._t

    def to_wall(self, monotonic: float) -> datetime:
        return self._wall_origin + timedelta(seconds=monotonic - self._origin)


def iso(dt: datetime) -> str:
    """ISO-8601 UTC with millisecond precision and a ``Z`` suffix."""
    return dt.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")

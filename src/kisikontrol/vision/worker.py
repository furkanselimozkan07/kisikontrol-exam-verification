"""Entry points executed inside inference worker processes (ADR-0009).

Each process loads the models once (``init_worker``) and then serves ``analyze`` calls.
Functions here must be importable at module level so ``spawn`` (Windows) works.
"""

from __future__ import annotations

import os
import time
from collections.abc import Sequence

import cv2

from kisikontrol.vision.analyzer import AnalyzerSettings, Embedding, FaceAnalyzer, FrameObservation

_analyzer: FaceAnalyzer | None = None


def init_worker(model_dir: str, settings: AnalyzerSettings) -> None:
    global _analyzer
    # One thread per process: parallelism comes from the number of processes.
    cv2.setNumThreads(1)
    _analyzer = FaceAnalyzer(model_dir, settings)


def analyze(data: bytes, references: Sequence[Embedding]) -> FrameObservation:
    if _analyzer is None:  # pragma: no cover - guarded by the pool initializer
        raise RuntimeError("worker not initialised")
    return _analyzer.analyze(data, references)


def ping(hold_s: float = 0.0) -> int:
    """Used at start-up to make sure every worker has loaded its models.

    ``hold_s`` keeps the worker busy briefly so that concurrent pings land on
    different processes (the pool starts processes lazily)."""
    if _analyzer is None:  # pragma: no cover
        raise RuntimeError("worker not initialised")
    if hold_s:
        time.sleep(hold_s)
    return os.getpid()

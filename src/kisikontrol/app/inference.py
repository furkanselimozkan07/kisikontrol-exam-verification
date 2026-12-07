"""Inference service: a pool of worker processes running the vision models (ADR-0009).

Why processes? The GIL lets only one thread run Python at a time; separate processes
analyse frames of different students truly in parallel, one per CPU core.
"""

from __future__ import annotations

import asyncio
import multiprocessing
import os
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from typing import Protocol

import structlog

from kisikontrol.infra.metrics import Metrics
from kisikontrol.vision import worker
from kisikontrol.vision.analyzer import AnalyzerSettings, Embedding, FrameObservation

log = structlog.get_logger(__name__)


class InferenceUnavailableError(RuntimeError):
    """The worker pool is down; the frame could not be analysed."""


class Inference(Protocol):
    @property
    def ready(self) -> bool: ...

    async def start(self) -> None: ...

    async def close(self) -> None: ...

    async def analyze(self, data: bytes, references: Sequence[Embedding]) -> FrameObservation:
        """Analyse one image. Raises ``FrameDecodeError`` for undecodable bytes."""


def default_worker_count() -> int:
    return max(1, (os.cpu_count() or 2) - 1)


class ProcessPoolInference:
    def __init__(
        self,
        model_dir: str,
        settings: AnalyzerSettings,
        workers: int = 0,
        metrics: Metrics | None = None,
    ) -> None:
        self._model_dir = model_dir
        self._settings = settings
        self._workers = workers or default_worker_count()
        self._metrics = metrics
        self._pool: ProcessPoolExecutor | None = None
        self._ready = False
        self._restart_lock = asyncio.Lock()

    @property
    def ready(self) -> bool:
        return self._ready

    @property
    def workers(self) -> int:
        return self._workers

    def _new_pool(self) -> ProcessPoolExecutor:
        # "spawn" behaves the same on Windows and Linux and is safe with threads.
        return ProcessPoolExecutor(
            max_workers=self._workers,
            mp_context=multiprocessing.get_context("spawn"),
            initializer=worker.init_worker,
            initargs=(self._model_dir, self._settings),
        )

    async def start(self) -> None:
        self._pool = self._new_pool()
        loop = asyncio.get_running_loop()
        # Touch every worker so the models are loaded before the first student arrives.
        pids = await asyncio.gather(
            *(loop.run_in_executor(self._pool, worker.ping, 0.3) for _ in range(self._workers))
        )
        self._ready = True
        log.info("inference.ready", workers=self._workers, pids=sorted(set(pids)))

    async def close(self) -> None:
        self._ready = False
        if self._pool is not None:
            self._pool.shutdown(wait=False, cancel_futures=True)
            self._pool = None

    async def _restart(self) -> None:
        async with self._restart_lock:
            log.error("inference.pool_broken_restarting")
            if self._metrics:
                self._metrics.worker_restarts.inc()
            await self.close()
            await self.start()

    async def analyze(self, data: bytes, references: Sequence[Embedding]) -> FrameObservation:
        if self._pool is None:
            raise InferenceUnavailableError("inference pool not started")
        loop = asyncio.get_running_loop()
        pool = self._pool
        try:
            return await loop.run_in_executor(pool, worker.analyze, data, tuple(references))
        except BrokenProcessPool as exc:
            if self._pool is pool:
                await self._restart()
            raise InferenceUnavailableError("inference worker crashed") from exc

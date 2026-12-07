"""Application factory and command-line entry point.

uv run kisikontrol-server --config config/default.toml
"""

from __future__ import annotations

import argparse
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from kisikontrol import __version__
from kisikontrol.api import control, http, stream
from kisikontrol.api.deps import Services
from kisikontrol.app.inference import Inference, ProcessPoolInference
from kisikontrol.app.manager import SessionManager
from kisikontrol.infra.clock import Clock, SystemClock
from kisikontrol.infra.config import Settings, load_settings
from kisikontrol.infra.logging import configure_logging
from kisikontrol.infra.metrics import Metrics
from kisikontrol.vision.analyzer import AnalyzerSettings
from kisikontrol.vision.registry import missing_models

log = structlog.get_logger(__name__)


class ConfigurationError(RuntimeError):
    pass


def check_settings(settings: Settings) -> None:
    if not settings.server.control_api_key.get_secret_value():
        raise ConfigurationError(
            "server.control_api_key is empty. Set KISIKONTROL__SERVER__CONTROL_API_KEY "
            "(the e-Sınav backend authenticates with it)."
        )


def default_inference(settings: Settings, metrics: Metrics) -> Inference:
    missing = missing_models(settings.workers.model_dir, liveness=settings.liveness.enabled)
    if missing:
        names = ", ".join(m.filename for m in missing)
        raise ConfigurationError(
            f"model files missing in {settings.workers.model_dir!r}: {names}. "
            "Run: uv run python tools/download_models.py"
        )
    return ProcessPoolInference(
        settings.workers.model_dir,
        AnalyzerSettings(max_width=settings.stream.width, liveness=settings.liveness.enabled),
        workers=settings.workers.count,
        metrics=metrics,
    )


def create_app(
    settings: Settings,
    *,
    inference: Inference | None = None,
    clock: Clock | None = None,
) -> FastAPI:
    check_settings(settings)
    metrics = Metrics()
    clock = clock or SystemClock()
    inference = inference or default_inference(settings, metrics)
    manager = SessionManager(settings, inference, clock, metrics)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        await inference.start()
        manager.start()
        log.info(
            "kisikontrol.started", version=__version__, stream_url=settings.server.stream_url()
        )
        try:
            yield
        finally:
            await manager.shutdown()
            await inference.close()
            log.info("kisikontrol.stopped")

    app = FastAPI(
        title="KisiKontrol",
        version=__version__,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
    )
    app.state.services = Services(settings, manager, inference, clock, metrics)
    # Lets the allowed e-Sınav origins load the SDK as a cross-origin ES module.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.server.stream_allowed_origins,
        allow_methods=["GET"],
    )
    app.include_router(http.router)
    app.include_router(control.router)
    app.include_router(stream.router)
    return app


def run(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="KisiKontrol server")
    parser.add_argument("--config", help="TOML configuration file", default=None)
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=None)
    args = parser.parse_args(argv)

    settings = load_settings(args.config)
    overrides = {}
    if args.host:
        overrides["host"] = args.host
    if args.port:
        overrides["port"] = args.port
    if overrides:
        settings = settings.model_copy(
            update={"server": settings.server.model_copy(update=overrides)}
        )
    configure_logging(settings.logging.level, settings.logging.json_output)
    try:
        app = create_app(settings)
    except ConfigurationError as exc:
        log.error("kisikontrol.config_error", error=str(exc))
        raise SystemExit(2) from exc
    uvicorn.run(
        app,
        host=settings.server.host,
        port=settings.server.port,
        log_level=settings.logging.level.lower(),
        ws_max_size=max(
            settings.limits.max_reference_bytes * 2, settings.limits.max_frame_bytes * 2
        ),
        proxy_headers=True,
    )


if __name__ == "__main__":  # pragma: no cover
    run()

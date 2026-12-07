"""HTTP endpoints: health, Prometheus metrics and the browser SDK."""

from __future__ import annotations

from importlib.resources import files

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from kisikontrol import __version__
from kisikontrol.api.deps import Services

router = APIRouter()

SDK_FILE = files("kisikontrol").joinpath("static/kisikontrol-client.js")


@router.get("/health")
async def health(request: Request) -> JSONResponse:
    s = Services.of(request)
    ready = s.inference.ready
    return JSONResponse(
        {
            "status": "ok" if ready else "starting",
            "ready": ready,
            "version": __version__,
            "active_sessions": s.manager.active_count,
            "max_sessions": s.settings.limits.max_sessions,
        },
        status_code=200 if ready else 503,
    )


@router.get("/metrics")
async def metrics(request: Request) -> Response:
    s = Services.of(request)
    return Response(s.metrics.render(), media_type="text/plain; version=0.0.4")


@router.get("/sdk/kisikontrol-client.js")
async def sdk() -> Response:
    return Response(
        SDK_FILE.read_text(encoding="utf-8"),
        media_type="text/javascript; charset=utf-8",
        headers={"Cache-Control": "no-cache"},
    )


@router.get("/")
async def root() -> JSONResponse:
    return JSONResponse(
        {
            "service": "KisiKontrol",
            "version": __version__,
            "control": "/v1/control",
            "stream": "/v1/stream",
            "sdk": "/sdk/kisikontrol-client.js",
            "health": "/health",
        }
    )

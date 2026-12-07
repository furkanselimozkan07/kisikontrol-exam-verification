"""Control channel ``/v1/control`` - e-Sınav backend <-> KisiKontrol (trusted, API key)."""

from __future__ import annotations

import contextlib

import structlog
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from kisikontrol.api.deps import Services
from kisikontrol.app.manager import ControlConnection
from kisikontrol.app.session import SessionCommandError
from kisikontrol.infra import protocol as p
from kisikontrol.infra.tokens import api_key_matches

log = structlog.get_logger(__name__)
router = APIRouter()

CLOSE_UNAUTHORIZED = 4401


def _bearer(ws: WebSocket) -> str | None:
    header = ws.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    return None


@router.websocket("/v1/control")
async def control_channel(ws: WebSocket) -> None:
    services = Services.of(ws)
    expected = services.settings.server.control_api_key.get_secret_value()
    if not api_key_matches(_bearer(ws), expected):
        log.warning("control.unauthorized", client=str(ws.client))
        await ws.close(code=CLOSE_UNAUTHORIZED, reason="UNAUTHORIZED")
        return
    await ws.accept()
    manager = services.manager
    conn = ControlConnection(ws.send_text, services.settings.limits.control_queue_size)
    conn.start()
    manager.connections.add(conn)
    services.metrics.control_connections.inc()
    log.info("control.connected", client=str(ws.client))
    try:
        while not conn.overflowed:
            raw = await ws.receive_text()
            await _handle(services, conn, raw)
    except WebSocketDisconnect:
        pass
    finally:
        manager.connections.discard(conn)
        services.metrics.control_connections.dec()
        await conn.stop()
        if conn.overflowed:
            with contextlib.suppress(Exception):
                await ws.close(code=1013, reason="client too slow; reconnect and resume")
        log.info("control.disconnected")


async def _handle(services: Services, conn: ControlConnection, raw: str) -> None:
    manager = services.manager
    try:
        env, payload = p.parse(raw, p.CONTROL_IN)
    except p.ProtocolError as exc:
        manager.send_error(
            conn, exc.code, exc.message, ref_id=exc.ref_id, fatal=exc.code == "UNSUPPORTED_VERSION"
        )
        return

    if env.type == "ping":
        conn.offer(p.encode("pong", p.Pong(ref_id=env.id)))
        return
    if env.type == "session.create":
        assert isinstance(payload, p.SessionCreate)
        await manager.create_session(conn, env, payload)
        return
    if env.type == "control.resume":
        assert isinstance(payload, p.ControlResume)
        manager.resume(conn, payload, env.id)
        return

    try:
        session = manager.get(env.session_id)
        if env.type == "monitoring.start":
            await session.start_monitoring()
        elif env.type == "verification.retry":
            await session.retry_verification()
        elif env.type == "session.end":
            assert isinstance(payload, p.SessionEnd)
            await session.end(payload.reason)
        elif env.type == "session.snapshot.request":
            snapshot = session.snapshot(env.id)
            conn.offer(p.encode("session.snapshot", snapshot, session_id=session.id))
            return
    except SessionCommandError as exc:
        manager.send_error(
            conn,
            exc.code,
            exc.message,
            ref_id=env.id,
            session_id=env.session_id,
            subcode=exc.subcode,
        )
        return
    except Exception:
        log.exception("control.command_failed", type=env.type)
        manager.send_error(
            conn, "INTERNAL_ERROR", "command failed", ref_id=env.id, session_id=env.session_id
        )
        return
    conn.offer(p.encode("ack", p.Ack(ref_id=env.id), session_id=session.id))

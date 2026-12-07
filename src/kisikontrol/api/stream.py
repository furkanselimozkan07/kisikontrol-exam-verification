"""Stream channel ``/v1/stream`` - student browser -> KisiKontrol (untrusted).

The browser authenticates with its one-session stream token, then sends raw JPEG frames
as binary messages. Size and rate limits protect the server (FR-STR-04, NFR-SEC-05).
"""

from __future__ import annotations

import asyncio
import contextlib

import structlog
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

from kisikontrol.api.deps import Services
from kisikontrol.app.session import StreamPeer
from kisikontrol.infra import protocol as p

log = structlog.get_logger(__name__)
router = APIRouter()

CLOSE_FORBIDDEN = 4403
CLOSE_UNAUTHORIZED = 4401
CLOSE_POLICY = 4429
RATE_STRIKES_TO_CLOSE = 25
"""Dropped-for-rate frames tolerated before disconnecting a misbehaving client."""


class WebSocketPeer(StreamPeer):
    def __init__(self, ws: WebSocket, session_id: str) -> None:
        self.ws = ws
        self.session_id = session_id
        self._lock = asyncio.Lock()
        self.closed = False

    async def send(self, msg_type: str, payload: BaseModel) -> None:
        if self.closed:
            return
        async with self._lock:
            try:
                await self.ws.send_text(p.encode(msg_type, payload, session_id=self.session_id))
            except Exception:
                self.closed = True

    async def close(self, reason: p.StreamCloseReason) -> None:
        if self.closed:
            return
        await self.send("stream.closed", p.StreamClosed(reason=reason))
        self.closed = True
        with contextlib.suppress(Exception):
            await self.ws.close(code=1000, reason=reason)


class TokenBucket:
    def __init__(self, rate: float, now: float) -> None:
        self.rate = rate
        self.capacity = max(1.0, rate)
        self.tokens = self.capacity
        self.updated = now

    def take(self, now: float) -> bool:
        self.tokens = min(self.capacity, self.tokens + (now - self.updated) * self.rate)
        self.updated = now
        if self.tokens >= 1.0:
            self.tokens -= 1.0
            return True
        return False


def origin_allowed(origin: str | None, allowed: list[str]) -> bool:
    if origin is None:
        return True  # non-browser client; Origin only protects against other websites
    return "*" in allowed or origin in allowed


async def _error(
    ws: WebSocket, code: p.ErrorCode, message: str, fatal: bool = False, subcode: str | None = None
) -> None:
    with contextlib.suppress(Exception):
        await ws.send_text(
            p.encode("error", p.ErrorMsg(code=code, message=message, fatal=fatal, subcode=subcode))
        )


@router.websocket("/v1/stream")
async def stream_channel(ws: WebSocket) -> None:
    services = Services.of(ws)
    settings = services.settings
    if not origin_allowed(ws.headers.get("origin"), settings.server.stream_allowed_origins):
        log.warning("stream.forbidden_origin", origin=ws.headers.get("origin"))
        await ws.close(code=CLOSE_FORBIDDEN, reason="FORBIDDEN_ORIGIN")
        return
    await ws.accept()

    # --- hello ---------------------------------------------------------------
    try:
        raw = await asyncio.wait_for(ws.receive_text(), timeout=settings.limits.hello_timeout_s)
        env, payload = p.parse(raw, p.STREAM_IN)
        if env.type != "stream.hello":
            raise p.ProtocolError("INVALID_MESSAGE", "first message must be stream.hello", env.id)
    except (TimeoutError, WebSocketDisconnect, KeyError, RuntimeError):
        with contextlib.suppress(Exception):
            await ws.close(code=CLOSE_UNAUTHORIZED, reason="HELLO_TIMEOUT")
        return
    except p.ProtocolError as exc:
        await _error(ws, exc.code, exc.message, fatal=True)
        await ws.close(code=CLOSE_UNAUTHORIZED, reason=exc.code)
        return
    assert isinstance(payload, p.StreamHello)
    session = services.manager.by_token(payload.stream_token)
    if session is None:
        await _error(ws, "INVALID_TOKEN", "stream token is invalid or expired", fatal=True)
        await ws.close(code=CLOSE_UNAUTHORIZED, reason="INVALID_TOKEN")
        return

    peer = WebSocketPeer(ws, session.id)
    services.metrics.stream_connections.inc()
    session.log.info("stream.connected", sdk=payload.client.sdk_version)
    await session.on_stream_connected(peer, payload.client.camera_label)

    limits = settings.limits
    clock = services.clock
    bucket = TokenBucket(limits.max_client_fps, clock.now())
    strikes = 0
    try:
        while not peer.closed:
            message = await ws.receive()
            if message["type"] == "websocket.disconnect":
                break
            data = message.get("bytes")
            if data is not None:
                now = clock.now()
                if len(data) > limits.max_frame_bytes:
                    services.metrics.frames_dropped.labels("too_large").inc()
                    await _error(
                        ws, "FRAME_REJECTED", "frame exceeds max_frame_bytes", subcode="TOO_LARGE"
                    )
                    continue
                if not bucket.take(now):
                    services.metrics.frames_dropped.labels("rate").inc()
                    strikes += 1
                    if strikes >= RATE_STRIKES_TO_CLOSE:
                        await peer.close("RATE_LIMITED")
                        break
                    continue
                strikes = max(0, strikes - 1)
                session.submit_frame(data, now)
                continue
            text = message.get("text")
            if text is None:
                continue
            try:
                env, payload = p.parse(text, p.STREAM_IN)
            except p.ProtocolError as exc:
                await _error(ws, exc.code, exc.message)
                continue
            if env.type == "client.event":
                assert isinstance(payload, p.ClientEvent)
                session.on_client_event(payload.code)
            elif env.type == "ping":
                await peer.send("pong", p.Pong(ref_id=env.id))
    except WebSocketDisconnect:
        pass
    except RuntimeError:
        pass  # socket already closed by a newer connection or by session.end
    finally:
        services.metrics.stream_connections.dec()
        session.on_stream_disconnected(peer)
        peer.closed = True
        session.log.info("stream.disconnected")

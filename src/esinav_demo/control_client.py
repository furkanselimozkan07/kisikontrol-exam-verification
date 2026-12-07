"""Control-channel client: how a real e-Sınav backend would talk to KisiKontrol.

Keeps one WebSocket open with the API key, correlates replies to requests by message
id, reconnects with exponential backoff and resumes every session with
``control.resume`` so no event is lost while it was offline.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

import structlog
import websockets

log = structlog.get_logger(__name__)

EventHandler = Callable[[dict[str, Any]], Awaitable[None]]
REPLY_TYPES = {"ack", "error", "session.created", "session.snapshot", "pong"}


class ControlError(Exception):
    def __init__(self, payload: dict[str, Any]) -> None:
        super().__init__(payload.get("message", "error"))
        self.code: str = payload.get("code", "INTERNAL_ERROR")
        self.subcode: str | None = payload.get("subcode")
        self.payload = payload


class ControlClient:
    def __init__(self, url: str, api_key: str, on_event: EventHandler) -> None:
        self.url = url
        self.api_key = api_key
        self.on_event = on_event
        self.connected = asyncio.Event()
        self.last_seq: dict[str, int] = {}
        self._ws: Any = None
        self._pending: dict[str, asyncio.Future[dict[str, Any]]] = {}
        self._task: asyncio.Task[None] | None = None
        self._stopping = False

    def start(self) -> None:
        self._task = asyncio.create_task(self._run(), name="control-client")

    async def stop(self) -> None:
        self._stopping = True
        if self._ws is not None:
            await self._ws.close()
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._task

    async def _run(self) -> None:
        backoff = 0.5
        while True:
            if self._stopping:
                return
            try:
                async with websockets.connect(
                    self.url,
                    additional_headers={"Authorization": f"Bearer {self.api_key}"},
                    max_size=16 * 1024 * 1024,
                    ping_interval=20,
                ) as ws:
                    self._ws = ws
                    backoff = 0.5
                    self.connected.set()
                    log.info("demo.control_connected", url=self.url)
                    if self.last_seq:
                        await self._send_raw(
                            "control.resume",
                            {
                                "sessions": [
                                    {"session_id": sid, "last_seq": seq}
                                    for sid, seq in self.last_seq.items()
                                ]
                            },
                        )
                    async for raw in ws:
                        await self._dispatch(json.loads(raw))
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.warning("demo.control_disconnected", error=str(exc))
            self.connected.clear()
            self._ws = None
            for fut in self._pending.values():
                if not fut.done():
                    fut.set_exception(ConnectionError("KisiKontrol connection lost"))
            self._pending.clear()
            if not self._stopping:
                await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 5.0)

    async def _dispatch(self, msg: dict[str, Any]) -> None:
        sid, seq = msg.get("session_id"), msg.get("seq")
        if sid and isinstance(seq, int):
            if seq <= self.last_seq.get(sid, 0):
                return  # duplicate after a resume
            self.last_seq[sid] = seq
        ref = msg.get("payload", {}).get("ref_id")
        if msg.get("type") in REPLY_TYPES and ref in self._pending:
            fut = self._pending.pop(ref)
            if not fut.done():
                fut.set_result(msg)
        try:
            await self.on_event(msg)
        except Exception:
            log.exception("demo.event_handler_failed", type=msg.get("type"))

    async def _send_raw(
        self, msg_type: str, payload: dict[str, Any], session_id: str | None = None
    ) -> str:
        msg_id = str(uuid.uuid4())
        body = {
            "v": 1,
            "type": msg_type,
            "id": msg_id,
            "session_id": session_id,
            "payload": payload,
        }
        await self._ws.send(json.dumps(body))
        return msg_id

    async def request(
        self,
        msg_type: str,
        payload: dict[str, Any] | None = None,
        session_id: str | None = None,
        wait_s: float = 20.0,
    ) -> dict[str, Any]:
        """Send a command and wait for its reply; raises ControlError on an error reply."""
        await asyncio.wait_for(self.connected.wait(), timeout=wait_s)
        msg_id = str(uuid.uuid4())
        fut: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        self._pending[msg_id] = fut
        body = {
            "v": 1,
            "type": msg_type,
            "id": msg_id,
            "session_id": session_id,
            "payload": payload or {},
        }
        await self._ws.send(json.dumps(body))
        try:
            reply = await asyncio.wait_for(fut, timeout=wait_s)
        finally:
            self._pending.pop(msg_id, None)
        if reply["type"] == "error":
            raise ControlError(reply["payload"])
        return reply

"""Session registry, control-channel fan-out, periodic ticks and reference processing."""

from __future__ import annotations

import asyncio
import base64
import binascii
import contextlib
from collections.abc import Awaitable, Callable
from datetime import timedelta

import structlog
from pydantic import BaseModel

from kisikontrol.app.inference import Inference, InferenceUnavailableError
from kisikontrol.app.session import ExamSession, SessionCommandError
from kisikontrol.domain.models import SessionMode, SessionState
from kisikontrol.infra import protocol as p
from kisikontrol.infra.clock import Clock, iso
from kisikontrol.infra.config import Settings
from kisikontrol.infra.metrics import Metrics
from kisikontrol.infra.tokens import new_stream_token, token_hash
from kisikontrol.vision.analyzer import Embedding, FrameDecodeError

log = structlog.get_logger(__name__)

TICK_INTERVAL_S = 0.25
MIN_SECOND_FACE_RATIO = 0.25
"""In a reference photo, faces smaller than this share of the main face are ignored
(e.g. a tiny face printed on a T-shirt or in the background)."""


class ControlConnection:
    """One e-Sınav backend connection. Messages are queued and sent by a writer task,
    so a slow client can never block the event loop."""

    def __init__(self, send: Callable[[str], Awaitable[None]], queue_size: int) -> None:
        self._send = send
        self.queue: asyncio.Queue[str | None] = asyncio.Queue(maxsize=queue_size)
        self.overflowed = False
        self._writer: asyncio.Task[None] | None = None

    def start(self) -> None:
        self._writer = asyncio.create_task(self._write(), name="control-writer")

    async def _write(self) -> None:
        while True:
            item = await self.queue.get()
            if item is None:
                return
            try:
                await self._send(item)
            except Exception:  # connection closed underneath us
                return

    def offer(self, message: str) -> None:
        try:
            self.queue.put_nowait(message)
        except asyncio.QueueFull:
            # Too slow: drop the connection; the client resumes with control.resume.
            self.overflowed = True

    async def stop(self) -> None:
        with contextlib.suppress(asyncio.QueueFull):
            self.queue.put_nowait(None)
        if self._writer is not None:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(self._writer, timeout=2)


class SessionManager:
    def __init__(
        self, settings: Settings, inference: Inference, clock: Clock, metrics: Metrics
    ) -> None:
        self.settings = settings
        self.inference = inference
        self.clock = clock
        self.metrics = metrics
        self.sessions: dict[str, ExamSession] = {}
        self._by_token: dict[str, str] = {}
        self._active_candidate: dict[tuple[str, str], str] = {}
        self.connections: set[ControlConnection] = set()
        self._ticker: asyncio.Task[None] | None = None

    # ================================================================= publishing
    def publish(self, session: ExamSession, msg_type: str, payload: BaseModel) -> None:
        session.seq += 1
        message = p.encode(
            msg_type,
            payload,
            session_id=session.id,
            seq=session.seq,
            ts=self.clock.to_wall(self.clock.now()),
        )
        session.buffer.append((session.seq, message))
        for conn in list(self.connections):
            conn.offer(message)

    def send_error(
        self,
        conn: ControlConnection,
        code: p.ErrorCode,
        message: str,
        *,
        ref_id: str | None = None,
        session_id: str | None = None,
        subcode: str | None = None,
        fatal: bool = False,
        details: dict[str, object] | None = None,
    ) -> None:
        conn.offer(
            p.encode(
                "error",
                p.ErrorMsg(
                    code=code,
                    subcode=subcode,
                    message=message,
                    ref_id=ref_id,
                    fatal=fatal,
                    details=details or {},
                ),
                session_id=session_id,
            )
        )

    # ================================================================= lifecycle
    def start(self) -> None:
        self._ticker = asyncio.create_task(self._tick_loop(), name="session-ticker")

    async def shutdown(self) -> None:
        if self._ticker is not None:
            self._ticker.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._ticker
        for session in list(self.sessions.values()):
            await session.end("SERVER_SHUTDOWN")
        for conn in list(self.connections):
            await conn.stop()

    async def _tick_loop(self) -> None:
        while True:
            await asyncio.sleep(TICK_INTERVAL_S)
            try:
                await self.tick()
            except Exception:
                log.exception("manager.tick_failed")

    async def tick(self) -> None:
        now = self.clock.now()
        retention = self.settings.limits.ended_session_retention_s
        for session in list(self.sessions.values()):
            try:
                await session.tick(now)
            except Exception:
                session.log.exception("session.tick_failed")
            if session.ended:
                self._release(session)
                if session.ended_at is not None and now - session.ended_at >= retention:
                    self.sessions.pop(session.id, None)
        self.metrics.sessions_active.set(self.active_count)

    def _release(self, session: ExamSession) -> None:
        self._by_token.pop(session.token_hash, None)
        key = (session.exam_id, session.candidate_id)
        if self._active_candidate.get(key) == session.id:
            del self._active_candidate[key]

    @property
    def active_count(self) -> int:
        return sum(1 for s in self.sessions.values() if not s.ended)

    # ================================================================= lookups
    def by_token(self, token: str) -> ExamSession | None:
        sid = self._by_token.get(token_hash(token))
        session = self.sessions.get(sid) if sid else None
        if session is None or session.ended:
            return None
        if session.state is SessionState.CREATED and self.clock.now() >= session.token_expires_at:
            return None
        return session

    def get(self, session_id: str | None) -> ExamSession:
        session = self.sessions.get(session_id or "")
        if session is None:
            raise SessionCommandError("UNKNOWN_SESSION", f"unknown session {session_id!r}")
        return session

    # ================================================================= commands
    async def _reference_embedding(self, ref: p.ReferenceImage | None) -> Embedding:
        if ref is None:
            raise SessionCommandError(
                "REFERENCE_INVALID", "OFFICIAL_PHOTO mode needs reference_image"
            )
        try:
            data = base64.b64decode(ref.data_base64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise SessionCommandError(
                "REFERENCE_INVALID", "reference_image is not valid base64", "DECODE_ERROR"
            ) from exc
        if len(data) > self.settings.limits.max_reference_bytes:
            raise SessionCommandError(
                "REFERENCE_INVALID", "reference image is too large", "TOO_LARGE"
            )
        try:
            obs = await self.inference.analyze(data, ())
        except FrameDecodeError as exc:
            raise SessionCommandError(
                "REFERENCE_INVALID", "reference image could not be decoded", "DECODE_ERROR"
            ) from exc
        faces = obs.faces
        if faces:
            main_area = faces[0].box[2] * faces[0].box[3]
            faces = [f for f in faces if f.box[2] * f.box[3] >= main_area * MIN_SECOND_FACE_RATIO]
        subcode = None
        if not faces:
            subcode, message = "NO_FACE", "no face found in the reference photo"
        elif len(faces) > 1:
            subcode, message = "MULTIPLE_FACES", "the reference photo contains more than one face"
        else:
            face = faces[0]
            q = self.settings.quality
            if (
                face.embedding is None
                or face.box[2] < q.min_reference_face_px
                or (face.sharpness or 0.0) < q.min_face_sharpness
            ):
                subcode, message = (
                    "LOW_QUALITY",
                    "the face in the reference photo is too small or blurry",
                )
            else:
                return face.embedding
        raise SessionCommandError("REFERENCE_INVALID", message, subcode)

    async def create_session(
        self, conn: ControlConnection, env: p.Envelope, cmd: p.SessionCreate
    ) -> None:
        key = (cmd.exam_id, cmd.candidate_id)
        previous = self.sessions.get(self._active_candidate.get(key, ""))
        if previous is not None and previous.ended:
            self._release(previous)  # ended since the last tick

        def reject(code: p.ErrorCode, message: str, subcode: str | None = None) -> None:
            self.metrics.sessions_rejected.labels(code).inc()
            self.send_error(conn, code, message, ref_id=env.id, subcode=subcode)

        if self.active_count >= self.settings.limits.max_sessions:
            reject("CAPACITY_EXCEEDED", "the server is at its session limit")
            return
        if key in self._active_candidate:
            reject("SESSION_ALREADY_ACTIVE", "this candidate already has an active session")
            return
        official: Embedding | None = None
        if cmd.mode is SessionMode.OFFICIAL_PHOTO:
            try:
                official = await self._reference_embedding(cmd.reference_image)
            except SessionCommandError as exc:
                reject(exc.code, exc.message, exc.subcode)
                return
            except InferenceUnavailableError:
                reject("INTERNAL_ERROR", "inference is temporarily unavailable")
                return
            if key in self._active_candidate:  # created concurrently while we analysed
                reject("SESSION_ALREADY_ACTIVE", "this candidate already has an active session")
                return

        token = new_stream_token()
        session = ExamSession(
            exam_id=cmd.exam_id,
            candidate_id=cmd.candidate_id,
            mode=cmd.mode,
            official_embedding=official,
            token_hash=token_hash(token),
            settings=self.settings,
            clock=self.clock,
            inference=self.inference,
            publisher=self.publish,
            metrics=self.metrics,
        )
        self.sessions[session.id] = session
        self._by_token[session.token_hash] = session.id
        self._active_candidate[key] = session.id
        self.metrics.sessions_active.set(self.active_count)
        expires = self.clock.to_wall(self.clock.now()) + timedelta(
            seconds=self.settings.limits.stream_token_ttl_s
        )
        session.log.info("session.created", exam_id=cmd.exam_id, mode=cmd.mode.value)
        self.publish(
            session,
            "session.created",
            p.SessionCreated(
                ref_id=env.id,
                exam_id=cmd.exam_id,
                candidate_id=cmd.candidate_id,
                mode=cmd.mode,
                stream_url=self.settings.server.stream_url(),
                stream_token=token,
                expires_at=iso(expires),
            ),
        )
        self.publish(
            session,
            "state.changed",
            p.StateChanged(previous=None, current=SessionState.CREATED, reason="CREATED"),
        )

    def resume(self, conn: ControlConnection, cmd: p.ControlResume, ref_id: str) -> None:
        for item in cmd.sessions:
            session = self.sessions.get(item.session_id)
            if session is None:
                self.send_error(
                    conn,
                    "UNKNOWN_SESSION",
                    "session not found (expired?)",
                    ref_id=ref_id,
                    session_id=item.session_id,
                )
                continue
            buffered = [(seq, msg) for seq, msg in session.buffer if seq > item.last_seq]
            first_available = session.buffer[0][0] if session.buffer else session.seq + 1
            if item.last_seq + 1 < first_available:
                self.send_error(
                    conn,
                    "EVENTS_LOST",
                    "some events are no longer buffered",
                    ref_id=ref_id,
                    session_id=session.id,
                    details={"from_seq": item.last_seq + 1, "to_seq": first_available - 1},
                )
            for _, msg in buffered:
                conn.offer(msg)

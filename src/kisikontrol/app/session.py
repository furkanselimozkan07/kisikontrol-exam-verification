"""One exam session: state machine + verification + monitoring + frame scheduling.

All methods run on the asyncio event loop. The only awaited work is frame inference,
which happens in the worker pool; at most one frame per session is in flight and at
most one newer frame waits (backpressure: older pending frames are replaced).
"""

from __future__ import annotations

import asyncio
import base64
import time
import uuid
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np
import structlog
from pydantic import BaseModel

from kisikontrol.app.analysis import FrameInterpreter, Interpretation
from kisikontrol.app.inference import Inference, InferenceUnavailableError
from kisikontrol.domain.models import (
    DomainEvent,
    Hint,
    SessionMode,
    SessionState,
    Tri,
    VerificationStatus,
    ViolationCode,
    ViolationEnded,
    ViolationStarted,
    WarningChanged,
    WarningCode,
)
from kisikontrol.domain.rules import MonitoringPolicy, MonitoringRuleEngine, RuleSettings
from kisikontrol.domain.scoring import Episode, risk_level, risk_score
from kisikontrol.domain.session import SessionStateMachine
from kisikontrol.domain.verification import (
    Failed,
    Pending,
    Succeeded,
    VerificationKind,
    VerificationPolicy,
    VerificationTracker,
)
from kisikontrol.infra import protocol as p
from kisikontrol.infra.clock import Clock, iso
from kisikontrol.infra.config import RuleConfig, Settings
from kisikontrol.infra.metrics import Metrics
from kisikontrol.vision.analyzer import Embedding, FrameDecodeError

log = structlog.get_logger(__name__)

HINT_TEXT: dict[Hint, str] = {
    Hint.LOW_LIGHT: "Ortam çok karanlık. Lütfen yüzünüzü aydınlatın.",
    Hint.NO_FACE: "Yüzünüz görünmüyor. Lütfen kameranın karşısına geçin.",
    Hint.MULTIPLE_FACES: "Kamerada birden fazla kişi var. Lütfen yalnız olun.",
    Hint.FACE_TOO_SMALL: "Kameraya biraz daha yaklaşın.",
    Hint.LOOK_AT_CAMERA: "Lütfen doğrudan kameraya bakın.",
    Hint.HOLD_STILL: "Lütfen sabit durun ve kameraya bakın.",
    Hint.MATCHING: "Kimliğiniz doğrulanıyor...",
    Hint.VERIFIED: "Kimliğiniz doğrulandı.",
    Hint.VERIFICATION_FAILED: "Kimlik doğrulanamadı. Lütfen gözetmene başvurun.",
    Hint.WAITING: "Sınavın başlaması bekleniyor.",
    Hint.MONITORING: "Sınav izleniyor. Başarılar!",
}

# Hints still worth showing during the exam: camera guidance only, never violation names.
MONITORING_HINTS = frozenset({Hint.LOW_LIGHT, Hint.NO_FACE, Hint.LOOK_AT_CAMERA})
HINT_MIN_INTERVAL_S = 1.0
FPS_WINDOW_S = 5.0
MAX_TEMPLATE_FRAMES = 16


class StreamPeer:
    """Abstract browser connection; the API layer provides the implementation."""

    async def send(self, msg_type: str, payload: BaseModel) -> None:
        raise NotImplementedError

    async def close(self, reason: p.StreamCloseReason) -> None:
        raise NotImplementedError


class SessionCommandError(Exception):
    def __init__(self, code: p.ErrorCode, message: str, subcode: str | None = None) -> None:
        super().__init__(message)
        self.code: p.ErrorCode = code
        self.message = message
        self.subcode = subcode


Publisher = Callable[["ExamSession", str, BaseModel], None]


def monitoring_policy(settings: Settings) -> MonitoringPolicy:
    m = settings.monitoring

    def rule(cfg: RuleConfig) -> RuleSettings:
        return RuleSettings(cfg.tolerance_s, cfg.clear_after_s, cfg.min_frames, cfg.enabled)

    return MonitoringPolicy(
        violations={ViolationCode(k): rule(v) for k, v in m.violations.items()},
        warnings={WarningCode(k): rule(v) for k, v in m.warnings.items()},
        max_frame_gap_s=m.max_frame_gap_s,
    )


@dataclass(slots=True)
class ViolationRecord:
    violation_id: str
    code: ViolationCode
    since: float
    ended_at: float | None = None


@dataclass(slots=True)
class _FrameSlot:
    busy: bool = False
    pending: tuple[bytes, float] | None = None
    counter: int = 0


@dataclass(slots=True)
class _Stats:
    analysed_at: deque[float] = field(default_factory=lambda: deque(maxlen=64))
    frames_dropped: int = 0


class ExamSession:
    def __init__(
        self,
        *,
        exam_id: str,
        candidate_id: str,
        mode: SessionMode,
        official_embedding: Embedding | None,
        token_hash: str,
        settings: Settings,
        clock: Clock,
        inference: Inference,
        publisher: Publisher,
        metrics: Metrics,
    ) -> None:
        self.id = str(uuid.uuid4())
        self.exam_id = exam_id
        self.candidate_id = candidate_id
        self.mode = mode
        self.token_hash = token_hash
        self.settings = settings
        self.clock = clock
        self.inference = inference
        self.metrics = metrics
        self._publish = publisher
        self.log = log.bind(session_id=self.id)

        now = clock.now()
        self.created_at = now
        self.token_expires_at = now + settings.limits.stream_token_ttl_s
        self.ended_at: float | None = None
        self.end_reason: str | None = None

        self.sm = SessionStateMachine()
        self._official = official_embedding
        self._template: Embedding | None = None
        self._resume_state = SessionState.VERIFIED
        self._verification: VerificationTracker | None = None
        self.verification_result: p.VerificationResult | None = None
        self._candidate_embeddings: dict[int, Embedding] = {}
        self._verify_dark = False
        self._engine: MonitoringRuleEngine | None = None
        self._monitoring_started_at: float | None = None
        self._monitored_s = 0.0
        self._interpreter = FrameInterpreter(settings)

        self.peer: StreamPeer | None = None
        self.stream_ever_connected = False
        self._stream_lost_at: float | None = None
        self._slot = _FrameSlot()
        self._stats = _Stats()
        self._last_jpeg: tuple[bytes, float] | None = None
        self._last_hint: tuple[Hint, float] | None = None
        self._last_status_at = now
        self._task: asyncio.Task[None] | None = None

        self.violations: dict[ViolationCode, ViolationRecord] = {}
        self.history: list[ViolationRecord] = []
        self.active_warnings: set[WarningCode] = set()

        # Event sequencing for the control channel (FR-SES-06).
        self.seq = 0
        self.buffer: deque[tuple[int, str]] = deque(maxlen=settings.limits.event_buffer_per_session)

    # ================================================================= helpers
    @property
    def state(self) -> SessionState:
        return self.sm.state

    @property
    def ended(self) -> bool:
        return self.sm.state is SessionState.ENDED

    def wall(self, t: float) -> str:
        return iso(self.clock.to_wall(t))

    def _references(self) -> tuple[Embedding, ...]:
        refs = [r for r in (self._template, self._official) if r is not None]
        return tuple(refs)

    def _set_state(self, target: SessionState, reason: str) -> None:
        previous = self.sm.transition(target)
        self.log.info("session.state", previous=previous.value, current=target.value, reason=reason)
        self._publish(
            self, "state.changed", p.StateChanged(previous=previous, current=target, reason=reason)
        )

    async def _send_peer(self, msg_type: str, payload: BaseModel) -> None:
        peer = self.peer
        if peer is not None:
            await peer.send(msg_type, payload)

    async def _hint(
        self, hint: Hint, progress: float | None = None, *, force: bool = False
    ) -> None:
        now = self.clock.now()
        if not force and self._last_hint is not None:
            last, at = self._last_hint
            if last is hint and now - at < HINT_MIN_INTERVAL_S * 3:
                return
            if last is not hint and now - at < HINT_MIN_INTERVAL_S and progress is None:
                return
        self._last_hint = (hint, now)
        await self._send_peer(
            "hint", p.HintMsg(code=hint, message=HINT_TEXT[hint], progress=progress)
        )

    def analysis_fps(self) -> float:
        now = self.clock.now()
        recent = [t for t in self._stats.analysed_at if now - t <= FPS_WINDOW_S]
        if len(recent) < 2:
            return 0.0
        span = max(recent[-1] - recent[0], 1e-6)
        return round((len(recent) - 1) / span, 2)

    def episodes(self) -> list[Episode]:
        now = self.clock.now()
        return [
            Episode(r.code, (r.ended_at if r.ended_at is not None else now) - r.since)
            for r in self.history
        ]

    def status(self) -> p.SessionStatus:
        score = risk_score(self.episodes())
        return p.SessionStatus(
            state=self.state,
            stream_connected=self.peer is not None,
            analysis_fps=self.analysis_fps(),
            active_violations=list(self.violations),
            active_warnings=sorted(self.active_warnings),
            risk_score=score,
            risk_level=risk_level(score).value,
        )

    # ================================================================= stream lifecycle
    async def on_stream_connected(self, peer: StreamPeer, camera_label: str | None = None) -> None:
        if self.ended:
            await peer.close("SESSION_ENDED")
            return
        old, self.peer = self.peer, peer
        if old is not None:
            await old.close("REPLACED_BY_NEW_CONNECTION")
        first = not self.stream_ever_connected
        self.stream_ever_connected = True
        self._stream_lost_at = None
        self._publish(
            self, "stream.status", p.StreamStatus(connected=True, camera_label=camera_label or None)
        )
        s = self.settings.stream
        await peer.send(
            "stream.ready",
            p.StreamReady(
                target_fps=s.target_fps,
                width=s.width,
                height=s.height,
                jpeg_quality=s.jpeg_quality,
                send_overlay=s.send_overlay,
            ),
        )
        now = self.clock.now()
        state = self.state
        if state is SessionState.CREATED:
            kind = (
                VerificationKind.OFFICIAL_PHOTO
                if self.mode is SessionMode.OFFICIAL_PHOTO
                else VerificationKind.ENROLLMENT
            )
            self._start_verification(kind, now)
            self._set_state(SessionState.VERIFYING, "STREAM_CONNECTED")
            await self._hint(Hint.HOLD_STILL, 0.0, force=True)
        elif not first and state in (SessionState.MONITORING, SessionState.VERIFIED):
            # V-10: after a reconnect the student must prove identity again.
            self._resume_state = state
            if state is SessionState.MONITORING:
                self._stop_monitoring(now)
            self._start_verification(VerificationKind.REVERIFICATION, now)
            self._set_state(SessionState.VERIFYING, "STREAM_RECONNECTED")
            await self._hint(Hint.HOLD_STILL, 0.0, force=True)
        elif state is SessionState.VERIFICATION_FAILED:
            await self._hint(Hint.VERIFICATION_FAILED, force=True)

    def on_stream_disconnected(self, peer: StreamPeer) -> None:
        if self.peer is not peer:
            return
        self.peer = None
        self._stream_lost_at = self.clock.now()
        if not self.ended:
            self._publish(self, "stream.status", p.StreamStatus(connected=False))

    def on_client_event(self, code: p.ClientEventCode) -> None:
        # Informational only: the browser is not trusted (ADR-0009).
        self._publish(
            self,
            "stream.status",
            p.StreamStatus(connected=self.peer is not None, client_event=code),
        )

    # ================================================================= frames
    def submit_frame(self, data: bytes, t: float) -> None:
        self.metrics.frames_received.inc()
        if self.state not in (
            SessionState.VERIFYING,
            SessionState.VERIFIED,
            SessionState.MONITORING,
        ):
            self.metrics.frames_dropped.labels("state").inc()
            return
        if self.settings.privacy.allow_proctor_snapshot:
            self._last_jpeg = (data, t)
        if self._slot.busy:
            if self._slot.pending is not None:
                self._stats.frames_dropped += 1
                self.metrics.frames_dropped.labels("backpressure").inc()
            self._slot.pending = (data, t)
            return
        self._slot.busy = True
        self._task = asyncio.create_task(self._run(data, t), name=f"frames-{self.id}")

    async def _run(self, data: bytes, t: float) -> None:
        item: tuple[bytes, float] | None = (data, t)
        try:
            while item is not None and not self.ended:
                await self._process(*item)
                item, self._slot.pending = self._slot.pending, None
        except Exception:  # one session's failure never affects the others
            self.log.exception("session.frame_loop_failed")
        finally:
            self._slot.busy = False
            self._slot.pending = None

    async def _process(self, data: bytes, t: float) -> None:
        started = time.perf_counter()
        try:
            obs = await self.inference.analyze(data, self._references())
        except FrameDecodeError:
            self.metrics.frames_dropped.labels("decode").inc()
            await self._send_peer(
                "error",
                p.ErrorMsg(
                    code="FRAME_REJECTED",
                    subcode="DECODE_ERROR",
                    message="frame is not a valid JPEG",
                ),
            )
            return
        except InferenceUnavailableError:
            self.metrics.frames_dropped.labels("inference").inc()
            return
        if self.ended:
            return
        self.metrics.inference_seconds.observe(time.perf_counter() - started)
        self.metrics.frames_analyzed.inc()
        self._stats.analysed_at.append(self.clock.now())
        interp = self._interpreter.interpret(obs, t, self._references())

        state = self.state
        if state is SessionState.VERIFYING:
            await self._on_verifying_frame(interp)
        elif state is SessionState.MONITORING and self._engine is not None:
            self._publish_domain(self._engine.on_frame(interp.analysis))
            await self._monitoring_hint(interp)
        elif state is SessionState.VERIFIED:
            await self._hint(Hint.WAITING)

        if self.settings.stream.send_overlay:
            await self._send_peer(
                "frame.result",
                p.FrameResult(
                    faces=[
                        p.OverlayFace(x=x, y=y, w=w, h=h, primary=pr)
                        for x, y, w, h, pr in interp.overlay
                    ],
                    brightness=round(interp.analysis.brightness, 1),
                    state=self.state,
                ),
            )

    async def _monitoring_hint(self, interp: Interpretation) -> None:
        if not self.settings.monitoring.student_hints:
            return
        a = interp.analysis
        hint = None
        if not a.lit:
            hint = Hint.LOW_LIGHT
        elif a.face_count == 0:
            hint = Hint.NO_FACE
        elif a.looking_away is Tri.TRUE:
            hint = Hint.LOOK_AT_CAMERA
        if hint is not None and hint in MONITORING_HINTS:
            await self._hint(hint)
        elif self._last_hint is not None and self._last_hint[0] in MONITORING_HINTS:
            await self._hint(Hint.MONITORING, force=True)

    # ================================================================= verification
    def _start_verification(self, kind: VerificationKind, now: float) -> None:
        v = self.settings.verification
        self._verification = VerificationTracker(
            VerificationPolicy(
                consecutive_frames=v.consecutive_frames,
                timeout_s=v.timeout_s,
                require_liveness=self.settings.liveness.enabled,
            ),
            kind,
            started_at=now,
        )
        self._candidate_embeddings.clear()
        self._interpreter.reset()

    async def _on_verifying_frame(self, interp: Interpretation) -> None:
        tracker = self._verification
        if tracker is None or tracker.finished:
            return
        self._slot.counter += 1
        frame_id = self._slot.counter
        self._set_verify_dark(not interp.analysis.lit)
        if interp.primary_embedding is not None and interp.analysis.face_count == 1:
            self._candidate_embeddings[frame_id] = interp.primary_embedding
            while len(self._candidate_embeddings) > MAX_TEMPLATE_FRAMES:
                self._candidate_embeddings.pop(next(iter(self._candidate_embeddings)))
        outcome = tracker.on_frame(interp.analysis, frame_id)
        await self._on_verification_outcome(outcome)

    def _set_verify_dark(self, dark: bool) -> None:
        """FR-VER-02: during verification a dark room is reported to e-Sınav at once."""
        if dark == self._verify_dark:
            return
        self._verify_dark = dark
        self._publish(self, "warning", p.WarningMsg(code=WarningCode.LOW_LIGHT, active=dark))

    async def _on_verification_outcome(self, outcome: Pending | Succeeded | Failed) -> None:
        tracker = self._verification
        assert tracker is not None
        if isinstance(outcome, Pending):
            await self._hint(outcome.hint, tracker.progress)
            return
        self._set_verify_dark(False)
        reverify = tracker.kind is VerificationKind.REVERIFICATION
        if isinstance(outcome, Succeeded):
            embs = [
                self._candidate_embeddings[i]
                for i in outcome.frame_ids
                if i in self._candidate_embeddings
            ]
            if embs:
                mean = np.mean(np.stack(embs), axis=0)
                self._template = (mean / max(float(np.linalg.norm(mean)), 1e-9)).astype(np.float32)
            self._candidate_embeddings.clear()
            result = p.VerificationResult(
                status=outcome.status,
                confidence=None if outcome.confidence is None else round(outcome.confidence, 3),
                reverification=reverify,
            )
            self.verification_result = (
                result if not reverify else self.verification_result or result
            )
            self.metrics.verifications.labels(outcome.status.value).inc()
            self._publish(self, "verification.result", result)
            if reverify and self._resume_state is SessionState.MONITORING:
                self._start_monitoring(self.clock.now())
                self._set_state(SessionState.MONITORING, "REVERIFIED")
                await self._hint(Hint.MONITORING, force=True)
            else:
                self._set_state(SessionState.VERIFIED, "VERIFIED")
                await self._hint(Hint.VERIFIED, 1.0, force=True)
            return
        # Failed
        result = p.VerificationResult(
            status=VerificationStatus.FAILED,
            confidence=None
            if outcome.best_confidence is None
            else round(outcome.best_confidence, 3),
            reason=outcome.reason,
            reverification=reverify,
        )
        self.verification_result = result
        self.metrics.verifications.labels("FAILED").inc()
        self._publish(self, "verification.result", result)
        self._set_state(SessionState.VERIFICATION_FAILED, outcome.reason.value)
        await self._hint(Hint.VERIFICATION_FAILED, force=True)

    # ================================================================= monitoring
    def _start_monitoring(self, now: float) -> None:
        self._engine = MonitoringRuleEngine(monitoring_policy(self.settings), started_at=now)
        self._monitoring_started_at = now

    def _stop_monitoring(self, now: float) -> None:
        if self._engine is not None:
            self._publish_domain(self._engine.stop(now))
            self._engine = None
        if self._monitoring_started_at is not None:
            self._monitored_s += now - self._monitoring_started_at
            self._monitoring_started_at = None

    def _publish_domain(self, events: list[DomainEvent]) -> None:
        for event in events:
            if isinstance(event, ViolationStarted):
                record = ViolationRecord(str(uuid.uuid4()), event.code, event.since)
                self.violations[event.code] = record
                self.history.append(record)
                self.metrics.violations.labels(event.code.value).inc()
                self.log.info("violation.started", code=event.code.value)
                self._publish(
                    self,
                    "violation.started",
                    p.ViolationStartedMsg(
                        violation_id=record.violation_id,
                        code=event.code,
                        condition_since=self.wall(event.since),
                        tolerance_s=event.tolerance_s,
                        details=event.details,
                    ),
                )
            elif isinstance(event, ViolationEnded):
                ended = self.violations.pop(event.code, None)
                if ended is None:
                    continue
                ended.ended_at = event.at
                self.log.info("violation.ended", code=event.code.value, duration_s=event.duration_s)
                self._publish(
                    self,
                    "violation.ended",
                    p.ViolationEndedMsg(
                        violation_id=ended.violation_id,
                        code=event.code,
                        duration_s=round(event.duration_s, 2),
                    ),
                )
            elif isinstance(event, WarningChanged):
                if event.active:
                    self.active_warnings.add(event.code)
                else:
                    self.active_warnings.discard(event.code)
                self._publish(
                    self,
                    "warning",
                    p.WarningMsg(code=event.code, active=event.active, details=event.details),
                )

    # ================================================================= commands
    async def start_monitoring(self) -> None:
        if self.state is not SessionState.VERIFIED:
            raise SessionCommandError(
                "INVALID_STATE", f"monitoring.start needs VERIFIED, session is {self.state}"
            )
        self._start_monitoring(self.clock.now())
        self._resume_state = SessionState.MONITORING
        self._set_state(SessionState.MONITORING, "MONITORING_STARTED")
        await self._hint(Hint.MONITORING, force=True)

    async def retry_verification(self) -> None:
        if self.state is not SessionState.VERIFICATION_FAILED:
            raise SessionCommandError(
                "INVALID_STATE",
                f"verification.retry needs VERIFICATION_FAILED, session is {self.state}",
            )
        kind = (
            VerificationKind.REVERIFICATION
            if self._template is not None and self._resume_state is SessionState.MONITORING
            else VerificationKind.OFFICIAL_PHOTO
            if self.mode is SessionMode.OFFICIAL_PHOTO
            else VerificationKind.ENROLLMENT
        )
        self._start_verification(kind, self.clock.now())
        self._set_state(SessionState.VERIFYING, "RETRY")
        await self._hint(Hint.HOLD_STILL, 0.0, force=True)

    def snapshot(self, ref_id: str) -> p.SessionSnapshot:
        if not self.settings.privacy.allow_proctor_snapshot:
            raise SessionCommandError(
                "SNAPSHOT_UNAVAILABLE", "proctor snapshots are disabled (ADR-0012)"
            )
        if self._last_jpeg is None or self.clock.now() - self._last_jpeg[1] > 10:
            raise SessionCommandError("SNAPSHOT_UNAVAILABLE", "no recent frame from this student")
        data, t = self._last_jpeg
        return p.SessionSnapshot(
            ref_id=ref_id,
            data_base64=base64.b64encode(data).decode("ascii"),
            captured_at=self.wall(t),
        )

    async def end(self, reason: str) -> None:
        if self.ended:
            return
        now = self.clock.now()
        if self._verification is not None and not self._verification.finished:
            self._verification.finished = True
        self._stop_monitoring(now)
        self.ended_at = now
        self.end_reason = reason
        self._set_state(SessionState.ENDED, reason)
        self._publish(self, "session.report", self.report())
        peer, self.peer = self.peer, None
        if peer is not None:
            await peer.close("SERVER_SHUTDOWN" if reason == "SERVER_SHUTDOWN" else "SESSION_ENDED")
        self._wipe_biometrics()

    def _wipe_biometrics(self) -> None:
        """NFR-SEC-07: nothing biometric survives the session."""
        self._official = None
        self._template = None
        self._candidate_embeddings.clear()
        self._last_jpeg = None
        self._slot.pending = None
        self._interpreter.reset()

    def report(self) -> p.SessionReport:
        now = self.ended_at if self.ended_at is not None else self.clock.now()
        episodes = self.episodes()
        totals: dict[str, float] = {}
        for e in episodes:
            totals[e.code.value] = round(totals.get(e.code.value, 0.0) + e.duration_s, 2)
        score = risk_score(episodes)
        monitored = self._monitored_s
        if self._monitoring_started_at is not None:
            monitored += now - self._monitoring_started_at
        return p.SessionReport(
            exam_id=self.exam_id,
            candidate_id=self.candidate_id,
            mode=self.mode,
            verification=self.verification_result,
            started_at=self.wall(self.created_at),
            ended_at=self.wall(now),
            end_reason=self.end_reason or "",
            monitored_s=round(monitored, 1),
            risk_score=score,
            risk_level=risk_level(score).value,
            violations=[
                p.ReportViolation(
                    violation_id=r.violation_id,
                    code=r.code,
                    started_at=self.wall(r.since),
                    duration_s=None if r.ended_at is None else round(r.ended_at - r.since, 2),
                )
                for r in self.history
            ],
            totals_s=totals,
        )

    # ================================================================= periodic
    async def tick(self, now: float) -> None:
        if self.ended:
            return
        state = self.state
        limits = self.settings.limits
        if state is SessionState.CREATED and now >= self.token_expires_at:
            await self.end("IDLE_TIMEOUT")
            return
        if (
            self.peer is None
            and self._stream_lost_at is not None
            and now - self._stream_lost_at >= limits.session_idle_timeout_s
        ):
            await self.end("IDLE_TIMEOUT")
            return
        if state is SessionState.VERIFYING and self._verification is not None:
            failed = self._verification.on_tick(now)
            if failed is not None:
                await self._on_verification_outcome(failed)
        elif state is SessionState.MONITORING and self._engine is not None:
            self._publish_domain(self._engine.on_tick(now))
        if (
            state is not SessionState.CREATED
            and now - self._last_status_at >= self.settings.session.status_interval_s
        ):
            self._last_status_at = now
            self._publish(self, "session.status", self.status())

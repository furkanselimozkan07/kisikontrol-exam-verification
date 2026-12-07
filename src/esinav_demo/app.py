"""Demo e-Sınav backend - a stand-in for BİDB's real exam system, for showcasing only.

It plays three roles the real e-Sınav will play:
* ÖBS (student registry): holds each student's official photo, in memory only;
* exam backend: opens KisiKontrol sessions on the control channel and relays state;
* proctor dashboard backend: turns KisiKontrol events into a live timeline.

Nothing here is written to disk. Restarting the demo forgets everything.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import contextlib
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from importlib.resources import files
from typing import Any

import httpx
import structlog
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from esinav_demo.control_client import ControlClient, ControlError
from esinav_demo.texts import (
    CLIENT_EVENT_TEXT,
    EXAM_EVENT_TEXT,
    REASON_TEXT,
    STATE_TEXT,
    VIOLATION_TEXT,
    WARNING_TEXT,
)

log = structlog.get_logger(__name__)
STATIC = files("esinav_demo").joinpath("static")

EXAM = {
    "id": "BIM453-ARA-DEMO",
    "title": "BIM453 Makine Öğrenmesine Giriş — Ara Sınav (demo)",
    "duration_min": 20,
    "questions": [
        {
            "q": "Aşırı öğrenmeyi (overfitting) azaltmak için aşağıdakilerden hangisi kullanılmaz?",
            "options": [
                "L2 düzenlileştirme",
                "Dropout",
                "Daha fazla eğitim verisi",
                "Modelin parametre sayısını artırmak",
            ],
        },
        {
            "q": "k-means algoritmasında k neyi ifade eder?",
            "options": [
                "Komşu sayısını",
                "Küme sayısını",
                "Öznitelik sayısını",
                "İterasyon sayısını",
            ],
        },
        {
            "q": "İkili sınıflandırmada ROC eğrisinin ekseni hangileridir?",
            "options": [
                "Kesinlik / Duyarlılık",
                "Yanlış pozitif oranı / Doğru pozitif oranı",
                "Doğruluk / Kayıp",
                "Eşik / F1",
            ],
        },
        {
            "q": "Gradyan inişinde öğrenme oranı çok büyük seçilirse ne olabilir?",
            "options": [
                "Kayıp ıraksayabilir",
                "Model hiç güncellenmez",
                "Eğitim verisi küçülür",
                "Düzenlileştirme kapanır",
            ],
        },
        {
            "q": "Çapraz doğrulamanın (cross-validation) temel amacı nedir?",
            "options": [
                "Eğitimi hızlandırmak",
                "Genelleme başarımını tahmin etmek",
                "Veriyi şifrelemek",
                "Öznitelik üretmek",
            ],
        },
    ],
}

NO_PATTERN = re.compile(r"^[0-9A-Za-z]{3,20}$")
MAX_PHOTO_BYTES = 4_000_000
TIMELINE_LIMIT = 500


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


# ============================================================ state


@dataclass
class Student:
    no: str
    name: str
    photo: bytes | None
    created_at: str = field(default_factory=now_iso)

    def public(self) -> dict[str, Any]:
        return {
            "no": self.no,
            "name": self.name,
            "has_photo": self.photo is not None,
            "created_at": self.created_at,
        }


@dataclass
class ExamSession:
    id: str
    student: Student
    mode: str
    stream_url: str
    stream_token: str
    started_at: str = field(default_factory=now_iso)
    state: str = "CREATED"
    stream_connected: bool = False
    verification: dict[str, Any] | None = None
    active: dict[str, str] = field(default_factory=dict)  # code -> violation_id
    counts: dict[str, int] = field(default_factory=dict)
    warnings: set[str] = field(default_factory=set)
    risk_score: int = 0
    risk_level: str = "LOW"
    fps: float = 0.0
    timeline: list[dict[str, Any]] = field(default_factory=list)
    unread: int = 0
    notes: list[dict[str, str]] = field(default_factory=list)
    messages: list[dict[str, str]] = field(default_factory=list)
    report: dict[str, Any] | None = None
    answers: dict[str, int] = field(default_factory=dict)
    finished: bool = False
    seq: int = 0

    def view(self) -> dict[str, Any]:
        last = self.timeline[-1] if self.timeline else None
        return {
            "id": self.id,
            "student": {"no": self.student.no, "name": self.student.name},
            "mode": self.mode,
            "state": self.state,
            "state_text": STATE_TEXT.get(self.state, self.state),
            "stream_connected": self.stream_connected,
            "verification": self.verification,
            "active_violations": list(self.active),
            "violation_counts": self.counts,
            "warnings": sorted(self.warnings),
            "risk_score": self.risk_score,
            "risk_level": self.risk_level,
            "fps": self.fps,
            "unread": self.unread,
            "started_at": self.started_at,
            "finished": self.finished,
            "last_event": last,
        }


class Hub:
    """WebSocket fan-out to proctor dashboards and student pages."""

    def __init__(self) -> None:
        self.proctors: set[WebSocket] = set()
        self.students: dict[str, set[WebSocket]] = {}

    async def _send(self, ws: WebSocket, data: dict[str, Any]) -> bool:
        try:
            await ws.send_json(data)
            return True
        except Exception:
            return False

    async def to_proctors(self, data: dict[str, Any]) -> None:
        for ws in list(self.proctors):
            if not await self._send(ws, data):
                self.proctors.discard(ws)

    async def to_student(self, session_id: str, data: dict[str, Any]) -> None:
        for ws in list(self.students.get(session_id, ())):
            if not await self._send(ws, data):
                self.students[session_id].discard(ws)


class DemoState:
    def __init__(self, kk_base: str, api_key: str) -> None:
        self.kk_base = kk_base.rstrip("/")
        ws_base = self.kk_base.replace("http://", "ws://").replace("https://", "wss://")
        self.students: dict[str, Student] = {}
        self.sessions: dict[str, ExamSession] = {}
        self.by_student: dict[str, str] = {}
        self.hub = Hub()
        self.control = ControlClient(f"{ws_base}/v1/control", api_key, self.on_kk_event)
        self.lock = asyncio.Lock()

    # ------------------------------------------------------------------ timeline
    async def add_event(
        self,
        s: ExamSession,
        kind: str,
        text: str,
        severity: str = "info",
        code: str | None = None,
        **extra: Any,
    ) -> None:
        s.seq += 1
        entry = {
            "id": f"{s.id}:{s.seq}",
            "session_id": s.id,
            "student": s.student.name,
            "student_no": s.student.no,
            "at": extra.pop("at", None) or now_iso(),
            "kind": kind,
            "code": code,
            "text": text,
            "severity": severity,
            **extra,
        }
        s.timeline.append(entry)
        del s.timeline[:-TIMELINE_LIMIT]
        if severity in ("high", "medium"):
            s.unread += 1
        await self.hub.to_proctors({"type": "event", "event": entry, "session": s.view()})

    async def push(self, s: ExamSession) -> None:
        await self.hub.to_proctors({"type": "session", "session": s.view()})
        await self.hub.to_student(
            s.id,
            {
                "type": "state",
                "state": s.state,
                "verification": s.verification,
                "finished": s.finished,
            },
        )

    # ------------------------------------------------------------------ KisiKontrol events
    async def on_kk_event(self, msg: dict[str, Any]) -> None:
        s = self.sessions.get(msg.get("session_id") or "")
        if s is None:
            return
        t, p = msg["type"], msg.get("payload", {})
        if t == "state.changed":
            s.state = p["current"]
            reason = REASON_TEXT.get(p.get("reason", ""), "")
            text = STATE_TEXT.get(s.state, s.state) + (f" ({reason})" if reason else "")
            # VERIFIED / VERIFICATION_FAILED / MONITORING already appear as verification
            # and exam events; only show the states that add information.
            quiet = s.state in ("CREATED", "VERIFIED", "VERIFICATION_FAILED") or (
                s.state == "MONITORING" and p.get("reason") == "MONITORING_STARTED"
            )
            if not quiet:
                await self.add_event(s, "state", text, code=s.state)
        elif t == "verification.result":
            s.verification = p
            status = p["status"]
            conf = p.get("confidence")
            conf_text = ""
            if conf is not None:
                conf_text = " — güven %99+" if conf >= 0.995 else f" — güven %{round(conf * 100)}"
            if status == "FAILED":
                reason = REASON_TEXT.get(p.get("reason") or "", p.get("reason") or "")
                await self.add_event(
                    s, "verification", f"Kimlik doğrulanamadı: {reason}", "high", status
                )
            elif status == "ENROLLED":
                await self.add_event(
                    s,
                    "verification",
                    "Resmi fotoğraf yok: yalnızca sınav başı kaydı alındı",
                    "medium",
                    status,
                )
            else:
                again = (
                    "Yeniden doğrulama başarılı" if p.get("reverification") else "Kimlik doğrulandı"
                )
                await self.add_event(s, "verification", again + conf_text, "info", status)
        elif t == "violation.started":
            code = p["code"]
            s.active[code] = p["violation_id"]
            s.counts[code] = s.counts.get(code, 0) + 1
            detail = ""
            if "face_count" in p.get("details", {}):
                detail = f" ({p['details']['face_count']} yüz)"
            await self.add_event(
                s,
                "violation",
                VIOLATION_TEXT.get(code, code) + detail,
                "high",
                code,
                violation_id=p["violation_id"],
                at=p.get("condition_since"),
            )
        elif t == "violation.ended":
            code = p["code"]
            s.active.pop(code, None)
            await self.add_event(
                s,
                "violation_end",
                f"Sona erdi: {VIOLATION_TEXT.get(code, code)} ({p['duration_s']:.1f} sn)",
                "info",
                code,
                violation_id=p["violation_id"],
            )
        elif t == "warning":
            code = p["code"]
            if p["active"]:
                s.warnings.add(code)
                await self.add_event(s, "warning", WARNING_TEXT.get(code, code), "medium", code)
            else:
                s.warnings.discard(code)
                await self.add_event(
                    s, "warning_end", f"Düzeldi: {WARNING_TEXT.get(code, code)}", "info", code
                )
        elif t == "stream.status":
            s.stream_connected = p["connected"]
            ev = p.get("client_event")
            if ev:
                sev = (
                    "medium"
                    if ev in ("PAGE_HIDDEN", "CAMERA_ENDED", "CAMERA_PERMISSION_DENIED")
                    else "info"
                )
                await self.add_event(s, "client", CLIENT_EVENT_TEXT.get(ev, ev), sev, ev)
            elif not p["connected"] and not s.finished:
                await self.add_event(
                    s, "client", "Kamera bağlantısı koptu", "medium", "DISCONNECTED"
                )
        elif t == "session.status":
            s.fps = p["analysis_fps"]
            s.risk_score = p["risk_score"]
            s.risk_level = p["risk_level"]
            s.warnings = set(p.get("active_warnings", []))
        elif t == "session.report":
            s.report = p
            s.risk_score = p["risk_score"]
            s.risk_level = p["risk_level"]
        await self.push(s)


# ============================================================ API models


class StudentIn(BaseModel):
    no: str = Field(min_length=3, max_length=20)
    name: str = Field(min_length=2, max_length=80)
    photo_base64: str | None = None


class LoginIn(BaseModel):
    no: str


class MessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)


class NoteIn(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


class ExamEventIn(BaseModel):
    code: str = Field(pattern="^(FULLSCREEN_EXIT|FULLSCREEN_ENTER|COPY|PASTE|CONTEXT_MENU)$")


class FinishIn(BaseModel):
    answers: dict[str, int] = Field(default_factory=dict)


# ============================================================ app


def create_demo_app(kk_base: str, api_key: str) -> FastAPI:
    state = DemoState(kk_base, api_key)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        state.control.start()
        yield
        await state.control.stop()

    app = FastAPI(title="e-Sınav demo", lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.demo = state

    def session_or_404(sid: str) -> ExamSession:
        s = state.sessions.get(sid)
        if s is None:
            raise HTTPException(404, "Oturum bulunamadı")
        return s

    def control_error(exc: ControlError) -> HTTPException:
        messages = {
            "REFERENCE_INVALID": {
                "NO_FACE": "Resmi fotoğrafta yüz bulunamadı. ÖBS kaydındaki fotoğrafı yenileyin.",
                "MULTIPLE_FACES": "Resmi fotoğrafta birden fazla yüz var. "
                "ÖBS kaydındaki fotoğrafı yenileyin.",
                "LOW_QUALITY": "Resmi fotoğraf çok küçük veya bulanık. "
                "ÖBS kaydındaki fotoğrafı yenileyin.",
                "DECODE_ERROR": "Resmi fotoğraf okunamadı.",
                "TOO_LARGE": "Resmi fotoğraf çok büyük.",
            },
            "CAPACITY_EXCEEDED": "Sunucu kapasitesi dolu. Lütfen birazdan tekrar deneyin.",
            "SESSION_ALREADY_ACTIVE": "Bu öğrencinin açık bir sınav oturumu var.",
            "INVALID_STATE": "Bu işlem oturumun şu anki durumunda yapılamaz.",
        }
        entry = messages.get(exc.code)
        text = (
            entry.get(exc.subcode or "", str(exc)) if isinstance(entry, dict) else entry or str(exc)
        )
        return HTTPException(409, {"code": exc.code, "subcode": exc.subcode, "message": text})

    # ------------------------------------------------------------------ pages
    pages = {
        "/": "index.html",
        "/ogrenci": "student.html",
        "/gozetmen": "proctor.html",
        "/kayit": "registry.html",
        "/rapor": "report.html",
    }
    for route, filename in pages.items():

        async def page(filename: str = filename) -> FileResponse:
            return FileResponse(
                str(STATIC.joinpath(filename)), headers={"Cache-Control": "no-cache"}
            )

        app.add_api_route(route, page, methods=["GET"], include_in_schema=False)

    # ------------------------------------------------------------------ system
    @app.get("/api/config")
    async def config() -> dict[str, Any]:
        return {
            "kk_base": state.kk_base,
            "sdk_url": f"{state.kk_base}/sdk/kisikontrol-client.js",
            "exam": EXAM,
        }

    @app.get("/api/health")
    async def health() -> JSONResponse:
        kk: dict[str, Any] = {"reachable": False}
        try:
            async with httpx.AsyncClient(timeout=2) as client:
                r = await client.get(f"{state.kk_base}/health")
                kk = {"reachable": True, **r.json()}
        except Exception as exc:
            kk["error"] = str(exc)
        return JSONResponse(
            {"demo": "ok", "control_connected": state.control.connected.is_set(), "kisikontrol": kk}
        )

    # ------------------------------------------------------------------ ÖBS (registry)
    @app.get("/api/students")
    async def list_students() -> list[dict[str, Any]]:
        return [s.public() for s in sorted(state.students.values(), key=lambda s: s.no)]

    @app.post("/api/students", status_code=201)
    async def add_student(body: StudentIn) -> dict[str, Any]:
        if not NO_PATTERN.match(body.no):
            raise HTTPException(422, "Öğrenci numarası 3-20 harf/rakam olmalı.")
        photo = None
        if body.photo_base64:
            data = body.photo_base64.split(",", 1)[-1]
            try:
                photo = base64.b64decode(data, validate=True)
            except (binascii.Error, ValueError) as exc:
                raise HTTPException(422, "Fotoğraf okunamadı.") from exc
            if len(photo) > MAX_PHOTO_BYTES:
                raise HTTPException(413, "Fotoğraf 4 MB'tan büyük olamaz.")
        student = Student(body.no, body.name.strip(), photo)
        state.students[body.no] = student
        return student.public()

    @app.delete("/api/students/{no}", status_code=204)
    async def delete_student(no: str) -> Response:
        state.students.pop(no, None)
        return Response(status_code=204)

    @app.get("/api/students/{no}/photo")
    async def student_photo(no: str) -> Response:
        s = state.students.get(no)
        if s is None or s.photo is None:
            raise HTTPException(404, "Fotoğraf yok")
        return Response(s.photo, media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    # ------------------------------------------------------------------ exam (student side)
    @app.post("/api/exam/login")
    async def login(body: LoginIn) -> dict[str, Any]:
        student = state.students.get(body.no.strip())
        if student is None:
            raise HTTPException(
                404, "Bu numarayla kayıtlı öğrenci yok. Önce ÖBS kayıt sayfasından ekleyin."
            )
        async with state.lock:
            existing = state.sessions.get(state.by_student.get(student.no, ""))
            if existing and existing.state != "ENDED":
                # Page reload: hand back the same session; KisiKontrol re-verifies (V-10).
                s = existing
            else:
                mode = "OFFICIAL_PHOTO" if student.photo else "ENROLLMENT_ONLY"
                payload: dict[str, Any] = {
                    "exam_id": EXAM["id"],
                    "candidate_id": student.no,
                    "mode": mode,
                }
                if student.photo:
                    payload["reference_image"] = {
                        "format": "jpeg",
                        "data_base64": base64.b64encode(student.photo).decode(),
                    }
                try:
                    reply = await state.control.request("session.create", payload, wait_s=30)
                except ControlError as exc:
                    raise control_error(exc) from exc
                except (TimeoutError, ConnectionError) as exc:
                    raise HTTPException(503, "KisiKontrol sunucusuna ulaşılamıyor.") from exc
                p = reply["payload"]
                s = ExamSession(
                    reply["session_id"], student, mode, p["stream_url"], p["stream_token"]
                )
                state.sessions[s.id] = s
                state.by_student[student.no] = s.id
                await state.add_event(s, "exam", "Sınava giriş yaptı", "info", "LOGIN")
                await state.push(s)
        return {
            "session_id": s.id,
            "stream_url": s.stream_url,
            "stream_token": s.stream_token,
            "mode": s.mode,
            "state": s.state,
            "student": {"no": student.no, "name": student.name},
            "exam": EXAM,
        }

    @app.post("/api/exam/{sid}/start")
    async def start_exam(sid: str) -> dict[str, Any]:
        s = session_or_404(sid)
        if s.state == "MONITORING":
            return {"state": s.state}
        try:
            await state.control.request("monitoring.start", session_id=sid)
        except ControlError as exc:
            raise control_error(exc) from exc
        await state.add_event(s, "exam", "Sınava başladı", "info", "EXAM_START")
        return {"state": "MONITORING"}

    @app.post("/api/exam/{sid}/event")
    async def exam_event(sid: str, body: ExamEventIn) -> dict[str, str]:
        s = session_or_404(sid)
        severity = "medium" if body.code in ("FULLSCREEN_EXIT", "PASTE", "COPY") else "info"
        await state.add_event(
            s, "exam", EXAM_EVENT_TEXT.get(body.code, body.code), severity, body.code
        )
        return {"ok": "true"}

    @app.post("/api/exam/{sid}/finish")
    async def finish_exam(sid: str, body: FinishIn) -> dict[str, Any]:
        s = session_or_404(sid)
        if not s.finished:
            s.answers = body.answers
            s.finished = True
            await state.add_event(s, "exam", "Sınavı teslim etti", "info", "SUBMIT")
            with contextlib.suppress(ControlError):
                await state.control.request(
                    "session.end", {"reason": "EXAM_FINISHED"}, session_id=sid
                )
        return {"finished": True}

    @app.get("/api/exam/{sid}/report")
    async def report(sid: str) -> dict[str, Any]:
        s = session_or_404(sid)
        return {
            "session": s.view(),
            "report": s.report,
            "timeline": s.timeline,
            "notes": s.notes,
            "messages": s.messages,
            "exam": {"id": EXAM["id"], "title": EXAM["title"]},
        }

    # ------------------------------------------------------------------ proctor actions
    @app.post("/api/proctor/{sid}/message")
    async def proctor_message(sid: str, body: MessageIn) -> dict[str, str]:
        s = session_or_404(sid)
        entry = {"at": now_iso(), "text": body.text}
        s.messages.append(entry)
        await state.hub.to_student(sid, {"type": "message", **entry})
        await state.add_event(s, "proctor", f"Gözetmen mesajı: {body.text}", "info", "MESSAGE")
        return {"ok": "true"}

    @app.post("/api/proctor/{sid}/ack")
    async def proctor_ack(sid: str) -> dict[str, Any]:
        s = session_or_404(sid)
        s.unread = 0
        await state.push(s)
        return s.view()

    @app.post("/api/proctor/{sid}/note")
    async def proctor_note(sid: str, body: NoteIn) -> dict[str, str]:
        s = session_or_404(sid)
        s.notes.append({"at": now_iso(), "text": body.text})
        await state.add_event(s, "proctor", f"Not eklendi: {body.text}", "info", "NOTE")
        return {"ok": "true"}

    @app.post("/api/proctor/{sid}/retry")
    async def proctor_retry(sid: str) -> dict[str, str]:
        s = session_or_404(sid)
        try:
            await state.control.request("verification.retry", session_id=sid)
        except ControlError as exc:
            raise control_error(exc) from exc
        await state.add_event(
            s, "proctor", "Gözetmen yeniden doğrulama izni verdi", "info", "RETRY"
        )
        return {"ok": "true"}

    @app.post("/api/proctor/{sid}/end")
    async def proctor_end(sid: str) -> dict[str, str]:
        s = session_or_404(sid)
        if s.state != "ENDED":
            s.finished = True
            await state.add_event(
                s, "proctor", "Gözetmen sınavı sonlandırdı", "high", "PROCTOR_ENDED"
            )
            with contextlib.suppress(ControlError):
                await state.control.request(
                    "session.end", {"reason": "PROCTOR_ENDED"}, session_id=sid
                )
            await state.hub.to_student(sid, {"type": "ended_by_proctor"})
        return {"ok": "true"}

    @app.get("/api/proctor/{sid}/snapshot")
    async def proctor_snapshot(sid: str) -> Response:
        session_or_404(sid)
        try:
            reply = await state.control.request(
                "session.snapshot.request", session_id=sid, wait_s=5
            )
        except ControlError as exc:
            raise HTTPException(404, exc.payload.get("message", "Görüntü yok")) from exc
        data = base64.b64decode(reply["payload"]["data_base64"])
        return Response(data, media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    @app.get("/api/sessions")
    async def sessions() -> list[dict[str, Any]]:
        return [s.view() for s in state.sessions.values()]

    # ------------------------------------------------------------------ live sockets
    @app.websocket("/ws/proctor")
    async def proctor_ws(ws: WebSocket) -> None:
        await ws.accept()
        state.hub.proctors.add(ws)
        recent: list[dict[str, Any]] = sorted(
            (e for s in state.sessions.values() for e in s.timeline[-50:]), key=lambda e: e["at"]
        )[-200:]
        await ws.send_json(
            {
                "type": "snapshot",
                "sessions": [s.view() for s in state.sessions.values()],
                "events": recent,
                "exam": {"id": EXAM["id"], "title": EXAM["title"]},
            }
        )
        try:
            while True:
                await ws.receive_text()  # keep-alive pings from the page
        except WebSocketDisconnect:
            pass
        finally:
            state.hub.proctors.discard(ws)

    @app.websocket("/ws/student/{sid}")
    async def student_ws(ws: WebSocket, sid: str) -> None:
        s = state.sessions.get(sid)
        if s is None:
            await ws.close(code=4404)
            return
        await ws.accept()
        state.hub.students.setdefault(sid, set()).add(ws)
        await ws.send_json(
            {
                "type": "state",
                "state": s.state,
                "verification": s.verification,
                "finished": s.finished,
            }
        )
        for m in s.messages[-5:]:
            await ws.send_json({"type": "message", **m})
        try:
            while True:
                await ws.receive_text()
        except WebSocketDisconnect:
            pass
        finally:
            state.hub.students.get(sid, set()).discard(ws)

    app.mount("/static", StaticFiles(directory=str(STATIC)), name="static")
    return app


def app_from_env() -> FastAPI:
    """Factory for ``uvicorn --factory esinav_demo.app:app_from_env`` (used by the E2E tests)."""
    import os

    return create_demo_app(os.environ["ESINAV_KK_BASE"], os.environ["ESINAV_KK_API_KEY"])

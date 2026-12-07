# Integration guide for the e-Sınav team

KisiKontrol needs two small integrations: **one WebSocket on the e-Sınav backend** and
**one script in the exam page**. The full contract is [`04-protocol.md`](04-protocol.md);
the demo backend in `src/esinav_demo/` is a working reference implementation.

## 1. Backend: control channel

1. Open `wss://<kisikontrol>/v1/control` with the header `Authorization: Bearer <API key>`.
   Keep it open; one connection serves all sessions. Reconnect with backoff if it drops.
2. When a student opens an exam, send `session.create` with the official photo (Base64 JPEG/PNG,
   ≤ 4 MB, one clear face). Wait for the reply with the same `ref_id`:
   `session.created` (contains `stream_url`, `stream_token`) or `error`.
3. Give `stream_url` and `stream_token` to the student's exam page (they belong to that student
   only; serve them over HTTPS to the authenticated student).
4. Listen to events and show them to the proctor: `state.changed`, `verification.result`,
   `violation.started/ended`, `warning`, `stream.status`, `session.status`, `session.report`.
5. When the student starts the exam: `monitoring.start`. When it ends: `session.end`.
6. Track the last `seq` per session; after a reconnect send `control.resume`; drop duplicates
   by `seq`.

Python reference: `src/esinav_demo/control_client.py` (request/reply correlation, reconnect,
resume, duplicate filtering).

```python
reply = await control.request(
    "session.create",
    {
        "exam_id": "BIM453-FINAL",
        "candidate_id": "12343613014",
        "mode": "OFFICIAL_PHOTO",
        "reference_image": {"format": "jpeg", "data_base64": photo_b64},
    },
)
stream_url, token = reply["payload"]["stream_url"], reply["payload"]["stream_token"]
```

Errors to handle: `REFERENCE_INVALID` (ask ÖBS for a better photo, or create the session with
`ENROLLMENT_ONLY` and tell the proctor), `SESSION_ALREADY_ACTIVE` (reuse the existing session
— e.g. a page reload), `CAPACITY_EXCEEDED` (retry later).

## 2. Exam page: SDK

```html
<video id="cam" autoplay muted playsinline></video>
<script type="module">
  import { KisiKontrolClient } from "https://<kisikontrol>/sdk/kisikontrol-client.js";
  const kk = new KisiKontrolClient({ streamUrl, streamToken, video: document.getElementById("cam") });
  kk.addEventListener("hint", (e) => showHint(e.detail.message));          // guidance for the student
  kk.addEventListener("overlay", (e) => drawFaceBoxes(e.detail.faces));    // optional
  kk.addEventListener("camera", (e) => e.detail.state !== "ready" && showCameraHelp(e.detail.code));
  kk.addEventListener("connection", (e) => setStatus(e.detail.state));
  await kk.start();
  // ... when the exam ends:
  kk.stop();
</script>
```

- The page origin must be listed in KisiKontrol's `server.stream_allowed_origins`.
- Camera access needs HTTPS (or `localhost`).
- The SDK sends nothing but frames and browser events; the page decides nothing.
- Hints are Turkish by default; use `detail.code` to show your own texts.

## 3. What the proctor should see
The demo dashboard (`/gozetmen`) shows a suggested design: tiles sorted by active violations
and risk, five violation indicators, an event feed, a detail view with the official photo, the
timeline, messaging, retry and "end exam" — always a human decision.

## 4. Checklist
- [ ] API key stored as a secret on both sides
- [ ] Exam page origin added to `stream_allowed_origins`
- [ ] Official photos available from ÖBS (quality checked)
- [ ] KVKK notice shown before the camera starts (BİDB)
- [ ] Proctor UI shows violations, warnings, client events and the report
- [ ] `control.resume` implemented

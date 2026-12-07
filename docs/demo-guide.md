# Demo guide

A 10-minute walkthrough for presenting KisiKontrol (e.g. to BİDB). Everything runs on one laptop.

## 1. Start

```bash
uv sync
uv run python tools/download_models.py   # once
uv run kisikontrol-demo
```

The launcher starts KisiKontrol on `:8080` with a fresh random API key, waits until the models
are loaded, starts the demo e-Sınav on `:8000` and opens the browser. Stop with `Ctrl+C`.

| Page | URL | Role |
|---|---|---|
| Home | http://localhost:8000 | links + server status |
| ÖBS registry | http://localhost:8000/kayit | stands in for the university registry |
| Student | http://localhost:8000/ogrenci | the exam page with the SDK |
| Proctor | http://localhost:8000/gozetmen | live dashboard |

Tip: put the proctor dashboard and the student page side by side (two windows), or show the
proctor dashboard on a second screen or projector.

## 2. Script

1. **Register.** On the ÖBS page add a student, open the camera and take the "official photo"
   (or upload one). Explain: in production this photo comes from ÖBS, not from the student.
2. **Proctor.** Open the dashboard: empty, waiting.
3. **System check.** As the student, log in with the number. The check covers browser, server,
   camera and light. Turn the room light off to show the darkness check.
4. **Notice.** The KVKK notice explains that nothing is stored (BİDB owns the real text).
5. **Verification.** Look at the camera: a green box follows the face and the progress bar
   fills. Verified in about 3–5 s. On the dashboard the tile changes to "Doğrulandı".
   - *Show:* hold a printed photo or a phone with a photo instead → it does not verify; after
     60 s the proctor sees "canlılık kontrolü geçilemedi" and can allow a retry.
6. **Exam.** Start the exam. Then demonstrate, watching the dashboard:
   - lean out of the camera for 2 s → nothing (the "pencil drop" tolerance);
   - leave for 5 s → **Y** bubble turns red after 3 s, ends when you return;
   - let a friend look over your shoulder for 3 s → **Ç** after 2 s;
   - let the friend sit in your place → **K** within a second;
   - hold your phone with your photo in front of the camera for 6 s → **S** after 5 s;
   - close the laptop lid / cover the camera / switch tabs → **B** and the tab event.
7. **Proctor tools.** Click the tile: official photo next to an on-demand live frame (demo
   only, ADR-0012), timeline, message to the student (appears on the exam page), notes,
   "Yeniden doğrulama izni ver", "Sınavı sonlandır" (a human decision).
8. **Report.** Submit the exam; open "Rapor": verification, risk score, violations with
   durations and the full timeline. Print to PDF.

## 3. Talking points
- Decisions are made on the server; the browser only sends pixels (ADR-0009).
- Tolerances are time-based and configurable (ADR-0007); values will be calibrated with BİDB.
- No image is stored; logs are redacted; biometric data is wiped at the end (ADR-0006).
- Measured cost and hardware sizing: `docs/08-capacity-plan.md`.
- Integration effort for e-Sınav: one WebSocket on the backend + one script tag in the exam page.

## 4. Troubleshooting

| Symptom | Fix |
|---|---|
| "Model files are missing" | `uv run python tools/download_models.py` |
| Camera permission denied | allow the camera in the address bar and reload |
| Port 8000/8080 in use | `uv run kisikontrol-demo --port 8001 --kk-port 8081` |
| Verification is slow on an old laptop | `uv run kisikontrol-demo --workers 1` (fewer processes, less memory) |
| Faces not found in a dark room | more light in front of the face; the hint says so |

The demo keeps everything in memory; restarting forgets all students and sessions.

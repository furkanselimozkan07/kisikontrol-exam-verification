# KisiKontrol – Exam Face Verification (Private)

Real-time face verification and exam-integrity monitoring module developed for the e-exam
(e-Sınav) system of Eskişehir Technical University's IT Department (BİDB).

> **Private.** Developed for an institutional system; do not publish without BİDB's approval.

## Features

- **Reference photo capture** – the user confirms the shot with `SPACE` (exactly one face required)
- **Identity verification** – combined LBP + HSV histogram similarity
- **Smooth camera loop** – UI refreshes every frame, analysis runs separately at 2 FPS
- **Real-time violation monitoring**

| Violation | Tolerance |
|---|---|
| `USER_MISSING` | 3 s |
| `MULTIPLE_FACES` | 2 s |
| `IDENTITY_MISMATCH` | immediate |
| `SPOOFING_ATTEMPT` | 5 s (draft) |

## Setup

```bash
python -m venv venv
venv\Scripts\activate          # Windows  (Linux/macOS: source venv/bin/activate)
pip install -r requirements.txt
python kisi_kontrol_local.py
```

Requirements: Python 3.8+, a webcam, OpenCV 4.8+.

The original Turkish documentation (controls, phases, configuration) is in
[`docs/README_tr.md`](docs/README_tr.md).

# 08 — Capacity plan

> **Why this document exists.** BİDB does not yet know the peak number of concurrent students
> or the server hardware (V-15, V-20). Instead of waiting, we plan with measured costs and
> explicit assumptions, and update the plan when better numbers arrive. BİDB can choose
> hardware from it.

## 1. Inputs

| Input | Value | Source |
|---|---|---|
| ESTÜ students | ≈ 15,000 | ESTÜ 2024 annual activity report |
| Analysis rate | 2 frames/s per student | specification |
| Frame | 640×480 JPEG, quality 0.75 | ADR-0009 |
| Server | Linux VM, Docker, no GPU | V-20 (assumption) |

## 2. Measured cost per frame

`uv run python tools/benchmark.py --frames 150` — one thread, real models, webcam-like frames
with one face. Measured 2026-12-07 on a shared cloud vCPU (x86-64, Python 3.13, OpenCV 5.1):

| Stage | p50 ms | p95 ms | mean ms |
|---|---|---|---|
| JPEG decode | 1.0 | 1.6 | 1.1 |
| YuNet detection | 16.3 | 31.7 | 19.0 |
| SFace alignment + embedding | 17.6 | 32.8 | 20.3 |
| MiniFASNet liveness (2 models) | 8.1 | 13.3 | 8.9 |
| **Total** | **43.2** | **80.4** | **49.3** |

Dedicated server cores are usually faster and steadier than a shared cloud vCPU; re-run the
benchmark on the target machine before buying hardware.

## 3. From cost to cores

```
sessions per core (theory) = 1000 ms / (2 fps × c)
c = 49 ms (mean)  -> 10.2 sessions/core     c = 80 ms (p95) -> 6.2 sessions/core
planning value at 60 % target CPU: 6 sessions/core (mean) … 3.7 (p95, conservative)
```

**Bandwidth:** 25–50 kB per frame → 0.4–0.8 Mbit/s per student (plan with 0.8).
**Memory:** ~300 MB per worker process (OpenCV + 4 models) + ~1 MB per session.

## 4. Profiles

| Profile | Concurrent students | vCPU (mean … conservative) | RAM | Inbound bandwidth |
|---|---|---|---|---|
| P1 pilot | 100 | 17 … 27 | 8–12 GB | ≈ 80 Mbit/s |
| **P2 standard — v1 target** | **300** | **50 … 80** | 16–24 GB | ≈ 240 Mbit/s |
| P3 large | 1,000+ | 170 … 270, or GPU | — | ≈ 800 Mbit/s |

P3 on CPU is expensive. Options (decided after M6, ADR-0011): batch inference on a GPU, or
scheduling very large exams in waves.

## 5. Levers that raise capacity

| Lever | Expected gain | Cost |
|---|---|---|
| Detect at 320×240 instead of 640×480 | detection ≈ ¼ cost (≈ 35 % of total) | very small faces missed (guarded by `min_face_px`) |
| Liveness every second frame | ≈ 10 % | spoof detection slightly later (still inside 5 s) |
| Embed only the largest face when there is one face | small | none |
| INT8 models | hardware-dependent | accuracy must be re-measured |
| Lower fps to 1 under overload (`stream.config`) | 2× | coarser timing for tolerances |

## 6. How it will be confirmed (M6)
1. `tools/benchmark.py` on the target VM.
2. Load test with N simulated students: increase N while achieved FPS ≥ 1.9 and violation
   latency ≤ tolerance + 1.5 s. Report "sessions per vCPU".
3. Replace the estimates in this document and send it to BİDB.

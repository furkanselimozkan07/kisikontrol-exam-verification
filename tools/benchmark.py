"""Measure the per-frame analysis cost on this machine (docs/08-capacity-plan.md).

    uv run python tools/benchmark.py [--frames 100]

Runs the real analyser single-threaded on webcam-like 640x480 JPEG frames built from the
public-domain test portraits (tools/fetch_test_assets.py) and prints p50/p95 per stage
plus the resulting "concurrent students per CPU core" estimate at 2 FPS.
"""

from __future__ import annotations

import argparse
import os
import platform
import statistics
import sys
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from kisikontrol.vision.analyzer import FaceAnalyzer  # noqa: E402
from support.frames import MODELS, jpeg, webcam_frame  # noqa: E402

TARGET_FPS = 2.0
HEADROOM = 0.6  # plan for 60 % CPU so peaks do not drop frames


def pct(values: list[float], q: float) -> float:
    s = sorted(values)
    return s[min(len(s) - 1, round(q * (len(s) - 1)))]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--frames", type=int, default=100)
    args = parser.parse_args(argv)

    cv2.setNumThreads(1)
    analyzer = FaceAnalyzer(MODELS)
    frames = [
        jpeg(webcam_frame(name, dx=dx, face_width=fw))
        for name in ("person_a_1.jpg", "person_b.jpg", "person_c.jpg")
        for dx, fw in ((0, 160), (30, 130), (-25, 190))
    ]
    reference = analyzer.analyze(frames[0]).faces[0].embedding
    assert reference is not None
    for f in frames:  # warm-up
        analyzer.analyze(f, [reference])

    timings: dict[str, list[float]] = {}
    for i in range(args.frames):
        obs = analyzer.analyze(frames[i % len(frames)], [reference])
        for stage, ms in obs.timings_ms.items():
            timings.setdefault(stage, []).append(ms)

    print(
        f"Machine: {platform.processor() or platform.machine()}, {os.cpu_count()} logical CPUs, "
        f"Python {platform.python_version()}, OpenCV {cv2.__version__}"
    )
    print(f"Frames: {args.frames}, 640x480 JPEG q75, 1 face, single thread\n")
    print(f"{'stage':<10}{'p50 ms':>10}{'p95 ms':>10}{'mean ms':>10}")
    for stage in ("decode", "detect", "embed", "liveness", "total"):
        v = timings[stage]
        print(f"{stage:<10}{pct(v, 0.5):>10.1f}{pct(v, 0.95):>10.1f}{statistics.mean(v):>10.1f}")

    p95 = pct(timings["total"], 0.95)
    per_core = 1000.0 / (TARGET_FPS * p95)
    print(f"\nTheoretical sessions per core at {TARGET_FPS:g} FPS (p95): {per_core:.1f}")
    print(f"Planning value with {HEADROOM:.0%} target CPU load: {per_core * HEADROOM:.1f} per core")
    print(f"Cores for 300 concurrent students: {300 / (per_core * HEADROOM):.0f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

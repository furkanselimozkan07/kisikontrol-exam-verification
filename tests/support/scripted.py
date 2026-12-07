"""A deterministic stand-in for the model pool (hexagonal architecture pays off here).

Frames are not JPEGs but small JSON "scene" descriptions, e.g.
``{"faces": 1, "who": "A", "spoof": 0.1, "brightness": 120}``. The real WebSocket path,
session logic and domain rules all run unchanged; only the neural networks are replaced.
"""

from __future__ import annotations

import json
import math
from collections.abc import Sequence
from typing import Any

import numpy as np

from kisikontrol.vision.analyzer import (
    Embedding,
    FaceObservation,
    FrameDecodeError,
    FrameObservation,
)


def _unit(seed: int) -> Embedding:
    v = np.random.default_rng(seed).normal(size=128).astype(np.float32)
    return v / np.linalg.norm(v)


PEOPLE: dict[str, Embedding] = {"A": _unit(1), "B": _unit(2), "C": _unit(3)}


def scene(**kw: Any) -> bytes:
    base: dict[str, Any] = {"faces": 1, "who": "A", "spoof": 0.05, "brightness": 120}
    base.update(kw)
    return json.dumps(base).encode()


class ScriptedInference:
    def __init__(self) -> None:
        self.calls = 0
        self.ready = False
        self.fail_next = False

    async def start(self) -> None:
        self.ready = True

    async def close(self) -> None:
        self.ready = False

    async def analyze(self, data: bytes, references: Sequence[Embedding]) -> FrameObservation:
        self.calls += 1
        if not data.startswith(b"{"):
            raise FrameDecodeError("not a scene")
        s = json.loads(data)
        obs = FrameObservation(width=640, height=480, brightness=float(s.get("brightness", 120)))
        who = s.get("who", "A")
        others = [k for k in PEOPLE if k != who]
        width = float(s.get("width", 160))
        yaw = float(s.get("yaw", 0.0))
        # Natural micro-motion so the frozen-scene detector sees a live person,
        # unless the scene asks for a perfectly still image.
        jitter = 0.0 if s.get("still") else 2.0 * math.sin(self.calls * 1.7)
        for i in range(int(s.get("faces", 1))):
            person = who if i == 0 else others[(i - 1) % len(others)]
            x = 240.0 + i * 170 + jitter
            y = 120.0 + jitter / 2
            eye = width * 0.35
            lms = (
                (x + width * 0.3, y + width * 0.4),
                (x + width * 0.3 + eye, y + width * 0.4),
                (x + width * 0.3 + eye / 2 + yaw * eye, y + width * 0.6),
                (x + width * 0.35, y + width * 0.8),
                (x + width * 0.65, y + width * 0.8),
            )
            emb = PEOPLE[person]
            face = FaceObservation(
                box=(x, y, width, width * 1.2),
                score=0.95,
                landmarks=lms,
                yaw_ratio=yaw,
                embedding=emb,
                similarity=max((float(np.dot(emb, r)) for r in references), default=None),
                sharpness=float(s.get("sharpness", 100.0)),
            )
            obs.faces.append(face)
        if obs.faces:
            if references:
                obs.primary = max(
                    range(len(obs.faces)), key=lambda i: obs.faces[i].similarity or -1
                )
            else:
                obs.primary = 0
            obs.spoof_probability = float(s.get("spoof", 0.05))
        return obs

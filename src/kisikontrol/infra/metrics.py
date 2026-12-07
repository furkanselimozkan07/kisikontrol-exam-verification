"""Prometheus metrics (NFR-MNT-06). One registry per app instance (tests create many)."""

from __future__ import annotations

from prometheus_client import (
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)


class Metrics:
    def __init__(self) -> None:
        self.registry = CollectorRegistry()
        r = self.registry
        self.sessions_active = Gauge(
            "kisikontrol_sessions_active", "Sessions not yet ended", registry=r
        )
        self.control_connections = Gauge(
            "kisikontrol_control_connections", "Open control connections", registry=r
        )
        self.stream_connections = Gauge(
            "kisikontrol_stream_connections", "Open student stream connections", registry=r
        )
        self.frames_received = Counter(
            "kisikontrol_frames_received", "Frames received from browsers", registry=r
        )
        self.frames_analyzed = Counter("kisikontrol_frames_analyzed", "Frames analysed", registry=r)
        self.frames_dropped = Counter(
            "kisikontrol_frames_dropped", "Frames dropped", ["reason"], registry=r
        )
        self.inference_seconds = Histogram(
            "kisikontrol_inference_seconds",
            "Time to analyse one frame (queue + model)",
            buckets=(0.02, 0.05, 0.1, 0.15, 0.25, 0.5, 1.0, 2.0),
            registry=r,
        )
        self.violations = Counter(
            "kisikontrol_violations", "Violations raised", ["code"], registry=r
        )
        self.verifications = Counter(
            "kisikontrol_verifications", "Verification outcomes", ["status"], registry=r
        )
        self.worker_restarts = Counter(
            "kisikontrol_worker_restarts", "Inference pool restarts", registry=r
        )
        self.sessions_rejected = Counter(
            "kisikontrol_sessions_rejected", "session.create rejections", ["code"], registry=r
        )

    def render(self) -> bytes:
        return generate_latest(self.registry)

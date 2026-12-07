"""Typed configuration: code defaults <- TOML file <- environment variables.

Every threshold, tolerance and limit lives here (no magic numbers in code). Secrets are
read from environment variables only, e.g. ``KISIKONTROL__SERVER__CONTROL_API_KEY``.

Environment override format: ``KISIKONTROL__<SECTION>__<KEY>[__<KEY>...]=<value>``;
values are parsed as JSON when possible (numbers, booleans, lists), else as strings.
"""

from __future__ import annotations

import json
import os
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator

ENV_PREFIX = "KISIKONTROL__"


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ServerSettings(_Section):
    host: str = "127.0.0.1"
    port: int = 8080
    public_stream_url: str | None = None
    """URL handed to browsers in ``session.created``; defaults to ws://host:port/v1/stream."""
    control_api_key: SecretStr = SecretStr("")
    stream_allowed_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:8000", "http://127.0.0.1:8000"]
    )
    """Browser origins allowed on the stream channel. ``*`` allows any (development only)."""

    def stream_url(self) -> str:
        if self.public_stream_url:
            return self.public_stream_url
        host = "localhost" if self.host in ("0.0.0.0", "127.0.0.1") else self.host  # noqa: S104
        return f"ws://{host}:{self.port}/v1/stream"


class LimitsSettings(_Section):
    max_reference_bytes: int = 4_000_000
    max_frame_bytes: int = 300_000
    max_client_fps: float = 5.0
    max_sessions: int = 300
    event_buffer_per_session: int = 500
    stream_token_ttl_s: float = 900.0
    """How long a new session waits for the browser to connect."""
    session_idle_timeout_s: float = 900.0
    """A session whose stream stays disconnected this long is ended."""
    ended_session_retention_s: float = 600.0
    """Ended sessions stay in memory this long so events can still be resumed."""
    hello_timeout_s: float = 5.0
    control_queue_size: int = 10_000


class WorkerSettings(_Section):
    count: int = 0
    """Inference worker processes; 0 = number of CPU cores minus one (at least 1)."""
    model_dir: str = "models"


class StreamSettings(_Section):
    target_fps: float = 2.0
    width: int = 640
    height: int = 480
    jpeg_quality: float = 0.75
    send_overlay: bool = True
    """Send face boxes back to the student page (no biometric data, only rectangles)."""


class SessionSettings(_Section):
    default_mode: Literal["OFFICIAL_PHOTO", "ENROLLMENT_ONLY"] = "OFFICIAL_PHOTO"
    status_interval_s: float = 5.0


class QualitySettings(_Section):
    min_brightness: float = 50.0
    """Mean frame luminance (0-255) below which the room counts as too dark."""
    min_face_sharpness: float = 12.0
    """Laplacian variance of the aligned 112x112 face crop."""
    min_face_px: int = 64
    """Minimum face width in a 640-pixel-wide frame."""
    max_yaw_ratio: float = 0.35
    """|nose offset| / eye distance above which the head counts as turned away."""
    min_reference_face_px: int = 60


class MatchingSettings(_Section):
    threshold: float = 0.85
    """Calibrated confidence needed for a match (BİDB spec: 85 %)."""
    calibration_k: float = 12.0
    calibration_c0: float = 0.2184
    """confidence = 1 / (1 + exp(-k * (cosine - c0))). Provisional values that map SFace's
    published cosine threshold 0.363 to 0.85; refit with tools/evaluate.py (ADR-0004)."""


class LivenessSettings(_Section):
    enabled: bool = True
    spoof_threshold: float = 0.5
    """MiniFASNet spoof probability above which a frame counts as a presentation attack."""
    static_window_s: float = 3.0
    static_max_motion: float = 0.004


class VerificationSettings(_Section):
    consecutive_frames: int = 3
    timeout_s: float = 60.0


class RuleConfig(_Section):
    tolerance_s: float
    clear_after_s: float = 1.0
    min_frames: int = 1
    enabled: bool = True


def _violation_defaults() -> dict[str, RuleConfig]:
    return {
        "USER_MISSING": RuleConfig(tolerance_s=3.0),
        "MULTIPLE_FACES": RuleConfig(tolerance_s=2.0),
        "IDENTITY_MISMATCH": RuleConfig(tolerance_s=0.5, min_frames=2),
        "SPOOFING_ATTEMPT": RuleConfig(tolerance_s=5.0, clear_after_s=1.5),
        "STREAM_INTERRUPTED": RuleConfig(tolerance_s=5.0),
    }


def _warning_defaults() -> dict[str, RuleConfig]:
    return {
        "LOW_LIGHT": RuleConfig(tolerance_s=5.0, clear_after_s=2.0),
        "LOOKING_AWAY": RuleConfig(tolerance_s=5.0),
    }


class MonitoringSettings(_Section):
    max_frame_gap_s: float = 1.5
    student_hints: bool = True
    """Send camera guidance (dark room, face not visible) to the student while monitoring.
    Violation names are never sent to the student (V-16)."""
    violations: dict[str, RuleConfig] = Field(default_factory=_violation_defaults)
    warnings: dict[str, RuleConfig] = Field(default_factory=_warning_defaults)

    @model_validator(mode="after")
    def _known_codes(self) -> MonitoringSettings:
        from kisikontrol.domain.models import ViolationCode, WarningCode

        for key in self.violations:
            ViolationCode(key)
        for key in self.warnings:
            WarningCode(key)
        missing = {c.value for c in ViolationCode} - self.violations.keys()
        if missing:
            raise ValueError(f"monitoring.violations is missing {sorted(missing)}")
        return self


class PrivacySettings(_Section):
    allow_proctor_snapshot: bool = False
    """Let the proctor request the latest camera frame on demand (ADR-0012). The frame is
    kept in memory only and is never stored. Disabled unless BİDB approves it."""


class LoggingSettings(_Section):
    level: str = "INFO"
    json_output: bool = False


class Settings(_Section):
    server: ServerSettings = Field(default_factory=ServerSettings)
    limits: LimitsSettings = Field(default_factory=LimitsSettings)
    workers: WorkerSettings = Field(default_factory=WorkerSettings)
    stream: StreamSettings = Field(default_factory=StreamSettings)
    session: SessionSettings = Field(default_factory=SessionSettings)
    quality: QualitySettings = Field(default_factory=QualitySettings)
    matching: MatchingSettings = Field(default_factory=MatchingSettings)
    liveness: LivenessSettings = Field(default_factory=LivenessSettings)
    verification: VerificationSettings = Field(default_factory=VerificationSettings)
    monitoring: MonitoringSettings = Field(default_factory=MonitoringSettings)
    privacy: PrivacySettings = Field(default_factory=PrivacySettings)
    logging: LoggingSettings = Field(default_factory=LoggingSettings)


def _deep_merge(base: dict[str, Any], override: Mapping[str, Any]) -> dict[str, Any]:
    result = dict(base)
    for key, value in override.items():
        if isinstance(value, Mapping) and isinstance(result.get(key), Mapping):
            result[key] = _deep_merge(dict(result[key]), value)
        else:
            result[key] = value
    return result


def _parse_env_value(raw: str) -> Any:
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw


def env_overrides(environ: Mapping[str, str]) -> dict[str, Any]:
    tree: dict[str, Any] = {}
    for name, raw in environ.items():
        if not name.startswith(ENV_PREFIX):
            continue
        path = [p.lower() for p in name[len(ENV_PREFIX) :].split("__") if p]
        if not path:
            continue
        # Rule codes are upper case in the config (monitoring.violations.USER_MISSING).
        if len(path) >= 3 and path[0] == "monitoring" and path[1] in ("violations", "warnings"):
            path[2] = path[2].upper()
        node = tree
        for part in path[:-1]:
            node = node.setdefault(part, {})
        node[path[-1]] = _parse_env_value(raw)
    return tree


def load_settings(
    path: str | Path | None = None, environ: Mapping[str, str] | None = None
) -> Settings:
    """Build settings from defaults, an optional TOML file and the environment."""
    data: dict[str, Any] = Settings().model_dump(mode="python")
    data["server"]["control_api_key"] = ""
    if path is not None:
        with Path(path).open("rb") as fh:
            data = _deep_merge(data, tomllib.load(fh))
    data = _deep_merge(data, env_overrides(os.environ if environ is None else environ))
    return Settings.model_validate(data)

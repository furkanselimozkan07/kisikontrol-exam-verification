"""Services shared by the endpoints, stored on ``app.state`` (manual dependency injection)."""

from __future__ import annotations

from dataclasses import dataclass

from starlette.requests import HTTPConnection

from kisikontrol.app.inference import Inference
from kisikontrol.app.manager import SessionManager
from kisikontrol.infra.clock import Clock
from kisikontrol.infra.config import Settings
from kisikontrol.infra.metrics import Metrics


@dataclass(slots=True)
class Services:
    settings: Settings
    manager: SessionManager
    inference: Inference
    clock: Clock
    metrics: Metrics

    @staticmethod
    def of(conn: HTTPConnection) -> Services:
        services = conn.app.state.services
        assert isinstance(services, Services)
        return services

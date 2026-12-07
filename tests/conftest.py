from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from support.frames import assets_available, models_available


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    skip_models = pytest.mark.skip(reason="models missing: uv run python tools/download_models.py")
    skip_assets = pytest.mark.skip(
        reason="assets missing: uv run python tools/fetch_test_assets.py"
    )
    have_models, have_assets = models_available(), assets_available()
    for item in items:
        if "models" in item.keywords and not have_models:
            item.add_marker(skip_models)
        if "assets" in item.keywords and not have_assets:
            item.add_marker(skip_assets)

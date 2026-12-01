"""Keep capability tests off the operator telemetry database."""

from __future__ import annotations

import os

import pytest


@pytest.fixture(autouse=True)
def _disable_user_telemetry(monkeypatch: pytest.MonkeyPatch) -> None:
    if os.environ.get("DOTS_TELEMETRY_DB") or os.environ.get("DOTS_TELEMETRY_CONFIG"):
        return
    monkeypatch.setenv("DOTS_TELEMETRY", "0")

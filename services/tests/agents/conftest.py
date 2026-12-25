"""Tests that put a stand-in for a hosted model behind the gateway run as an operator who accepted the provider's
standard terms; `test_gateway.py` covers what happens when nobody did."""
from __future__ import annotations

import pytest

from agora.modules.agents import gateway


@pytest.fixture(autouse=True)
def _standard_terms_accepted(monkeypatch):
    monkeypatch.setenv(gateway.STANDARD_RETENTION_ENV, "1")
    monkeypatch.delenv(gateway.ZERO_RETENTION_ENV, raising=False)

"""Tests that put a stand-in for a hosted model behind the gateway run as an operator who accepted the provider's
standard terms; `test_gateway.py` covers what happens when nobody did."""
from __future__ import annotations

import pytest

from agora.modules.agents import background, gateway


@pytest.fixture(autouse=True)
def _standard_terms_accepted(monkeypatch):
    monkeypatch.setenv(gateway.STANDARD_RETENTION_ENV, "1")
    monkeypatch.delenv(gateway.ZERO_RETENTION_ENV, raising=False)


@pytest.fixture(autouse=True)
def _answers_at_once(monkeypatch):
    """On Postgres too, AI work runs inside the request here, so a test can look at the result right away. The real
    after-commit pool, with its threads and own connections, is covered by tests/pg/test_agents_concurrency.py."""
    monkeypatch.setattr(background, "_inline", lambda db: background.INLINE)

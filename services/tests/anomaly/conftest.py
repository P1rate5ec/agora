import pytest

from agora.modules.anomaly import matches


@pytest.fixture
def notes(monkeypatch):
    """Every notification the module sends: (user_id, kind, title, body, data)."""
    sent = []
    monkeypatch.setattr(matches, "notify", lambda db, uid, kind, title, body="", data=None: sent.append((uid, kind, title, body, data)))
    return sent

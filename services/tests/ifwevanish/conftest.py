import pytest


@pytest.fixture(autouse=True)
def _flag(monkeypatch):
    monkeypatch.setenv("AGORA_FLAG_IFWEVANISH", "1")

import pytest

from .helpers import Phone


@pytest.fixture
def connected(monkeypatch):
    pairs: set[frozenset] = set()
    from agora.modules.requests import api as requests_api

    monkeypatch.setattr(requests_api, "are_connected", lambda db, a, b: frozenset((a, b)) in pairs)
    monkeypatch.setattr(requests_api, "connections_of", lambda db, u: [x for p in pairs if u in p for x in p - {u}])
    return pairs


@pytest.fixture
def connect(connected):
    def _connect(a, b) -> None:
        connected.add(frozenset((a.id, b.id)))

    return _connect


@pytest.fixture
def pair(client, make_user, connect):
    """Two connected members, each with one OpenPGP device."""
    a, b = make_user("Ada"), make_user("Ben")
    connect(a, b)
    return Phone(client, a).register(), Phone(client, b).register()

import pytest

from agora.core import groups


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("AGORA_NEARMISS_REQUIRE_VERIFIED", "0")  # no paper sources in tests (checked below)


@pytest.fixture
def world(db, make_user):
    users = [make_user(f"Person{i}") for i in range(5)]
    gs = [groups.create_group(db, f"Teamgroup{i}", u.id) for i, u in enumerate(users)]
    db.commit()
    return users, gs

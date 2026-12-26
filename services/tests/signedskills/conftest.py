from __future__ import annotations

import pytest

from agora.modules.signedskills import runner, service


@pytest.fixture
def world(make_user, monkeypatch, client):
    author, endorser, rando = make_user("A"), make_user("B"), make_user("R")
    experts = {author.id, endorser.id}
    monkeypatch.setattr(service, "expert_evidence", lambda db, uid: {"papers": 1, "badges": [], "verified": uid in experts})
    runner.set_runner(runner.FakeSkillRunner())
    yield author, endorser, rando, client
    runner.set_runner(None)

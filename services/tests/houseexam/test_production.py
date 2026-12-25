"""On a live server nothing pretends: no test model, no built-in AI without a provider, no storage without its key."""
from __future__ import annotations

import pytest

from agora.core.config import get_settings
from agora.core.errors import BadRequest
from agora.core.groups import create_group
from agora.modules.houseexam import providers, service
from agora.modules.houseexam.runners import FakeRunner
from agora.modules.houseexam.store import ExamStoreUnavailable


@pytest.fixture
def live(monkeypatch):
    def go():
        monkeypatch.setenv("AGORA_ENV", "production")
        get_settings.cache_clear()
    yield go
    get_settings.cache_clear()


def test_fake_model_is_for_development_only(db, make_user, live):
    a = make_user("A")
    g = create_group(db, "Lab", a.id, [], ai_policy="read")
    exam = service.create_exam(db, g.id, a.id, "Exam")
    assert exam.approved_providers == ["fake"] and isinstance(service.make_runner(db, exam, a.id, "fake"), FakeRunner)
    live()
    with pytest.raises(BadRequest, match="dev and tests only"):
        service.make_runner(db, exam, a.id, "fake")
    with pytest.raises(BadRequest):
        service.set_providers(db, exam, ["fake"])
    assert service.create_exam(db, g.id, a.id, "Second").approved_providers == []
    models = {m["id"]: m for m in providers.catalogue(db, exam)}
    assert "fake" not in models
    assert not models["builtin:standard"]["available"] and "no AI service" in models["builtin:standard"]["why_not"]


def test_questions_are_never_stored_under_a_guessable_key(db, make_user, live, monkeypatch):
    a = make_user("A")
    g = create_group(db, "Lab", a.id, [])
    exam = service.create_exam(db, g.id, a.id, "Exam")
    live()
    item = {"question": "q", "reference": "r", "kind": "exact"}
    with pytest.raises(ExamStoreUnavailable):
        service.add_item(db, exam, a.id, item)
    monkeypatch.setenv("AGORA_HOUSEEXAM_MASTER_KEY", "k" * 40)
    assert service.item_content(db, exam, service.add_item(db, exam, a.id, item))["reference"] == "r"


def test_modules_it_leans_on_may_be_off(db, make_user, client, monkeypatch):
    from .helpers import E, add_items, opt_in, setup, start

    a, _b, _o, g, exam = setup(db, make_user, client)
    add_items(client, exam["id"], a)
    opt_in(db, a)
    from tests.conftest import auth

    monkeypatch.setenv("AGORA_FEATURE_AGENTS", "off")
    monkeypatch.setenv("AGORA_FEATURE_WORKSPACES", "off")
    d = client.get(f"{E}/{exam['id']}", headers=auth(a)).json()
    assert d["ai_drafting"]["available"] is False and "not switched on" in d["ai_drafting"]["why_not"]
    assert start(client, exam["id"], a, "builtin:standard").status_code == 403
    assert client.post(f"{E}/{exam['id']}/draft", json={"material": [{"text": "x"}]}, headers=auth(a)).status_code == 409
    assert client.get(f"/v1/houseexam/storage/{g.id}", headers=auth(a)).json() == {"local": True, "group_server": False}
    r = client.post(E, json={"group_id": g.id, "title": "x", "store": "group_server"}, headers=auth(a))
    assert r.status_code == 400

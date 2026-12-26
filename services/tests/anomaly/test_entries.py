"""Logging, reading, changing and deleting a result."""
import hashlib
import json

import pytest

from agora.core import embeddings, events
from agora.core.groups import add_member
from agora.core.models import Group
from agora.core.release_gate import FeatureUnavailable
from agora.modules.anomaly import api, service
from agora.modules.anomaly import signature as sg
from agora.modules.anomaly.models import AnomalyEntry
from tests.conftest import auth

from .helpers import BASE, REWORDED, answer, days_pass, log, matches, pair, run_job


def scrambled(entry=BASE, **kw):
    return {"mode": "hash_only", "label": "my odd band", "sha256": "ab" * 32,
            "signature": sg.to_json(sg.scrambled(sg.build(entry))), **kw}


def private(client, user, **kw):
    return client.post("/v1/anomaly/entries", json=scrambled(**kw), headers=auth(user))


def patch(client, user, eid, **kw):
    return client.patch(f"/v1/anomaly/entries/{eid}", json=kw, headers=auth(user))


def test_private_and_complete(client, make_user):
    a, b = make_user(), make_user()
    r = log(client, a)
    assert r.status_code == 201 and r.json()["sealed_at"] and r.json()["comparing"] == "waiting"
    eid = r.json()["id"]
    for call in (client.get, client.delete):
        assert call(f"/v1/anomaly/entries/{eid}", headers=auth(b)).status_code == 404
    assert patch(client, b, eid, label="x").status_code == 404
    assert client.get("/v1/anomaly/entries", headers=auth(b)).json() == []


@pytest.mark.parametrize(("change", "says"), [
    ({"quantity": ""}, "what you measured"), ({"direction": ""}, "which way it went"), ({"system": "samples"}, "Name what you studied"),
    ({"quantity": "value"}, "Name what you measured"), ({"observed": "it was higher", "conditions": ""}, "Say a little more")])
def test_too_thin_is_explained(client, make_user, change, says):
    r = log(client, make_user(), **change)
    assert r.status_code == 422 and says in r.json()["detail"]


def test_an_agent_cannot_log_or_read(client, make_user):
    bot = make_user(is_agent=True)
    assert log(client, bot).status_code == 403
    assert client.get("/v1/anomaly/entries", headers=auth(bot)).status_code == 403


def test_group_entries(client, db, make_user):
    a, b, c = make_user("Ann"), make_user(), make_user()
    g = Group(name="lab", created_by=a.id)
    db.add(g)
    db.flush()
    add_member(db, g.id, a.id, "admin")
    add_member(db, g.id, b.id)
    db.commit()
    eid = log(client, a, group_id=g.id).json()["id"]
    seen = client.get(f"/v1/anomaly/entries/{eid}", headers=auth(b)).json()
    assert seen["mine"] is False and seen["author_name"] == "Ann" and "comparing" not in seen
    assert patch(client, b, eid, label="x").status_code == 403
    assert client.delete(f"/v1/anomaly/entries/{eid}", headers=auth(b)).status_code == 403
    assert client.get(f"/v1/anomaly/entries/{eid}", headers=auth(c)).status_code == 404
    assert log(client, c, group_id=g.id).status_code == 403


def test_limits_count_new_and_rewritten_entries(client, make_user):
    a = make_user()
    ids = [log(client, a, magnitude=f"{i + 2}x").json()["id"] for i in range(service.MAX_ENTRIES_PER_DAY - 1)]
    assert patch(client, a, ids[0], magnitude="9x").status_code == 200
    assert log(client, a).status_code == 429 and patch(client, a, ids[1], magnitude="9x").status_code == 429
    assert patch(client, a, ids[1], label="renaming is free").status_code == 200
    client.delete(f"/v1/anomaly/entries/{ids[0]}", headers=auth(a))
    assert log(client, a).status_code == 429  # deleting gives nothing back


def test_changing_the_facts_restarts_the_wait_and_reseals(client, db, make_user):
    a = make_user()
    first = log(client, a).json()
    days_pass(db)
    assert client.get("/v1/anomaly/entries", headers=auth(a)).json()[0]["comparing"] == "on"
    r = patch(client, a, first["id"], label="typo", free_text="more notes").json()
    assert r["comparing"] == "on" and r["sha256"] != first["sha256"]
    r = patch(client, a, first["id"], observed="band tripled in intensity after the inhibitor treatment", magnitude="3x").json()
    assert r["comparing"] == "waiting" and r["system"] == BASE["system"] and r["magnitude"] == "3x"
    assert patch(client, a, first["id"], system="").status_code == 422
    assert patch(client, a, first["id"], seek_match=False).json()["comparing"] == "off"


def test_the_sealed_text_proves_the_fingerprint(client, db, make_user):
    a = make_user()
    log(client, a)
    out = api.export_user_data(db, a.id)["entries"][0]
    assert hashlib.sha256(out["sealed_text"].encode()).hexdigest() == out["sha256"]
    assert json.loads(out["sealed_text"])["observed"] == BASE["observed"]


def test_works_with_seals_switched_off(client, monkeypatch, make_user):
    from agora.modules.seal import api as seal

    a = make_user()
    sealed = log(client, a).json()["id"]

    def off(*_a, **_k):
        raise FeatureUnavailable("seal")

    monkeypatch.setattr(seal, "seal_hash", off)
    monkeypatch.setattr(seal, "get_seal", off)
    assert log(client, a, magnitude="3x").status_code == 201
    rows = client.get("/v1/anomaly/entries", headers=auth(a))
    assert rows.status_code == 200 and {r["sealed_at"] for r in rows.json()} == {None} and sealed


def test_hints_tell_the_author_what_was_not_understood(client, make_user):
    a = make_user()
    r = log(client, a, direction="up", observed="the band dropped after the inhibitor treatment", magnitude="quite big").json()
    assert len(r["hints"]) == 2 and "sounds like" in r["hints"][0]
    assert log(client, a).json()["hints"] == []


def test_older_words_for_the_direction_are_understood(client, make_user):
    a = make_user()
    assert log(client, a, direction="Increased").json()["direction"] == "up"
    assert log(client, a, direction="sideways").json()["direction"] == "other"


# ---- scrambled words only -----------------------------------------------------------------------------------------

def test_scrambled_entries_keep_no_sentence(client, db, make_user):
    a = make_user()
    r = private(client, a, free_text="secret note", observed="secret words")
    assert r.status_code == 201, r.text
    row = db.query(AnomalyEntry).one()
    assert row.free_text is None and all(getattr(row, k) is None for k in service.DESCRIPTOR)
    assert "secret" not in json.dumps(api.export_user_data(db, a.id)) and r.json()["label"] == "my odd band"


def test_scrambled_and_plain_entries_match_each_other(client, db, make_user, notes):
    a, b = make_user(), make_user()
    log(client, a)
    assert private(client, b, entry=REWORDED).status_code == 201
    days_pass(db)
    assert run_job(db) == 1 and len(notes) == 2


@pytest.mark.parametrize("bad", [
    {"sha256": "nope"}, {"signature": None}, {"signature": {"version": 1, "direction": "up", "words": {"system": ["plain words"]}}},
    {"signature": {"version": 1, "direction": "up", "words": {}}}, {"signature": {"version": 99, "direction": "up", "words": {}}},
    {"vector": [0.1] * 256, "embedder": "made/up@256"}])
def test_bad_scrambled_entries_are_refused(client, make_user, bad):
    assert private(client, make_user(), **bad).status_code == 422


def test_scrambled_entries_from_older_word_lists_are_not_compared(client, db, make_user):
    a = make_user()
    eid = private(client, a).json()["id"]
    row = db.get(AnomalyEntry, eid)
    row.signature = {**row.signature, "version": 0}
    db.commit()
    days_pass(db)
    assert run_job(db) == 0
    assert client.get(f"/v1/anomaly/entries/{eid}", headers=auth(a)).json()["comparing"] == "outdated"


def test_vocabulary_and_options(client, make_user):
    a = make_user()
    v = client.get("/v1/anomaly/vocabulary", headers=auth(a)).json()
    assert v["version"] == sg.VERSION and v["synonyms"]
    o = client.get("/v1/anomaly/options", headers=auth(a)).json()
    assert o["meaning"] is False and o["directions"] == list(sg.DIRECTIONS)


# ---- comparing by meaning needs permission ------------------------------------------------------------------------

class Model:
    """Stands for a self-hosted model whose threshold was measured."""
    model_name, dim = "nomic-ai/nomic-embed-text-v1.5", 256

    def __init__(self):
        self.seen = []

    def embed(self, texts):
        self.seen += texts
        return [[1.0] + [0.0] * 255 for _ in texts]


def test_nothing_is_embedded_without_permission(client, db, make_user):
    model = Model()
    embeddings.set_embedder(model)
    a, b = make_user(), make_user()
    far = {**REWORDED, "observed": "surprisingly intense readout"}  # too few shared words
    eid = log(client, a).json()["id"]
    log(client, b, **far, compare_meaning=True)
    assert model.seen == []  # never while the member waits, only in the worker
    days_pass(db)
    assert run_job(db) == 0 and len(model.seen) == 1 and "private note" not in model.seen[0]
    assert patch(client, a, eid, compare_meaning=True).status_code == 200
    assert run_job(db) == 1
    db.expire_all()
    assert db.get(AnomalyEntry, eid).embedder == "nomic-ai/nomic-embed-text-v1.5@256"
    patch(client, a, eid, compare_meaning=False)
    db.expire_all()
    assert db.get(AnomalyEntry, eid).vector is None and db.get(AnomalyEntry, eid).embedder is None


def test_the_default_stand_in_is_never_used_as_a_model(client, db, make_user):
    a = make_user()
    eid = log(client, a, compare_meaning=True).json()["id"]
    days_pass(db)
    run_job(db)
    db.expire_all()
    assert db.get(AnomalyEntry, eid).vector is None


# ---- account deletion ---------------------------------------------------------------------------------------------

def test_deleting_the_account_leaves_no_words_and_no_id(client, db, make_user, notes):
    a, b = make_user(), make_user()
    mid = pair(client, db, a, b)
    assert len(api.export_user_data(db, a.id)["entries"]) == 1
    events.publish(db, "user.deleted", {"user_id": a.id})
    db.commit()
    row = db.query(AnomalyEntry).filter_by(creator_id="deleted").one()
    assert row.sha256 and not any(getattr(row, k) for k in (*service.DESCRIPTOR, "free_text", "label", "signature", "vector"))
    assert api.export_user_data(db, a.id) == {"entries": [], "matches": []}
    # the other side is not told: it looks like a match still waiting, and stays that way after a yes
    assert matches(client, b)[0]["status"] == "pending"
    assert answer(client, b, mid).json()["status"] == "pending"

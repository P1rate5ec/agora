"""Who may read what, where skills are installed, who is told, and what stays after an account is gone."""
from __future__ import annotations

import pytest

from agora.core import events, groups
from agora.modules.signedskills import api, installs, service
from agora.modules.signedskills.models import SSInstall, SSKey, SSRevocation, SSSignature, SSSkill, SSVersion
from tests.conftest import auth
from tests.signedskills.helpers import PKG, URL, draft, install, publish, register, sign_and_test


@pytest.fixture
def notes(monkeypatch):
    got = []
    real = events.publish
    monkeypatch.setattr(events, "publish", lambda d, t, p, *a, **k: (got.append(p) if t == "notify" else None, real(d, t, p, *a, **k))[1])
    return got


def _bot(db, make_user, owner, name="Helper (AI)"):
    bot = make_user(name)
    bot.is_agent, bot.owner_user_id = True, owner.id
    db.commit()
    return bot


# ---- evidence ---------------------------------------------------------------------------------------------------------
def test_only_confirmed_work_makes_an_expert(db, make_user, monkeypatch):
    from agora.modules.integrations import api as integ
    from agora.modules.profile import api as prof

    u = make_user()
    works, badges = [{"title": "claimed", "unverified": True}, {"title": "no flag"}], ["ORCID-verified"]
    monkeypatch.setattr(integ, "works_for", lambda d, uid: works)
    monkeypatch.setattr(prof, "persona_for", lambda d, uid: {"badges": badges})
    assert service.expert_evidence(db, u.id) == {"papers": 0, "badges": [], "verified": False}
    works.append({"title": "confirmed", "unverified": False})
    assert service.expert_evidence(db, u.id)["papers"] == 1
    works.clear()
    badges.append("Postdoc, biology")
    assert service.expert_evidence(db, u.id) == {"papers": 0, "badges": ["Postdoc, biology"], "verified": True}


# ---- reading ---------------------------------------------------------------------------------------------------------
def test_an_unpublished_version_exists_for_its_author_only(world, db):
    author, endorser, rando, client = world
    _, v = publish(client, author)
    d = draft(client, author, {**PKG, "instructions": "Secret method."}, v["skill_id"])
    url = f"{URL}/versions/{d['version_id']}"
    assert client.get(url, headers=auth(author)).status_code == 200
    calls = [client.get(url, headers=auth(rando)), client.get(url, headers=auth(endorser, "admin")),
             client.post(f"{url}/test", headers=auth(endorser)), client.post(f"{url}/sign", json={"signature": "x"}, headers=auth(endorser)),
             client.post(f"{url}/endorse", json={"signature": "x"}, headers=auth(endorser)), install(client, rando, d["version_id"], "agent", rando.id),
             client.post(f"{url}/revoke", json={}, headers=auth(rando)), client.get(f"{URL}/versions/nope", headers=auth(rando))]
    assert {(r.status_code, r.text) for r in calls} == {(404, '{"detail":"version not found"}')}
    assert client.post(f"{url}/revoke", json={}, headers=auth(author)).status_code == 409  # delete it instead
    seen = client.get(f"{URL}/versions/{v['version_id']}", headers=auth(rando)).json()
    assert [x["version"] for x in seen["versions"]] == [1]
    assert client.get(f"{URL}/revocations", headers=auth(rando)).json() == []


def test_a_withdrawn_text_is_no_longer_handed_out(world):
    author, _, rando, client = world
    _, v = publish(client, author)
    url = f"{URL}/versions/{v['version_id']}"
    client.post(f"{url}/revoke", json={"reason": "wrong units"}, headers=auth(author))
    seen = client.get(url, headers=auth(rando)).json()
    assert seen["content"] is None and seen["test_results"] is None and seen["withdrawn"]["reason"] == "wrong units"
    assert client.get(url, headers=auth(author)).json()["content"]["instructions"] == PKG["instructions"]
    assert client.get(f"{URL}/skills", headers=auth(rando)).json() == []


def test_directory_shows_the_newest_version_and_respects_blocks(world, db):
    author, _, rando, client = world
    s, v = publish(client, author)
    publish(client, author, {**PKG, "description": "100% careful", "changes": "Two sources."}, s, v["skill_id"])
    d = client.get(f"{URL}/skills", headers=auth(rando)).json()
    assert [(x["version"], x["author"]["name"]) for x in d] == [(2, "A")]
    assert len(client.get(f"{URL}/skills?q=lit 100%25", headers=auth(rando)).json()) == 1
    assert client.get(f"{URL}/skills?q=_____", headers=auth(rando)).json() == []
    from agora.modules.moderation import service as mod
    mod.block(db, rando.id, author.id)
    db.commit()
    assert client.get(f"{URL}/skills", headers=auth(rando)).json() == []
    assert client.get(f"{URL}/versions/{v['version_id']}", headers=auth(rando)).status_code == 404


# ---- installs --------------------------------------------------------------------------------------------------------
def test_places_by_name_update_and_remove(world, db, make_user, notes):
    author, endorser, rando, client = world
    bot = _bot(db, make_user, rando)
    mine = groups.create_group(db, "Lab", rando.id, [author.id])
    other = groups.create_group(db, "Elsewhere", author.id, [rando.id])
    db.commit()
    places = client.get(f"{URL}/targets", headers=auth(rando)).json()
    assert [(p["kind"], p["name"]) for p in places] == [("group", "Lab"), ("agent", "Helper (AI)")]
    s, v = publish(client, author)
    for kind, tid in (("group", mine.id), ("agent", bot.id)):
        assert install(client, rando, v["version_id"], kind, tid).status_code == 201
    assert install(client, rando, v["version_id"], "group", other.id).status_code == 403
    assert install(client, endorser, v["version_id"], "agent", bot.id).status_code == 403
    got = api.installed_skills(db, "agent", bot.id)
    assert {k: got[0][k] for k in ("version_id", "name", "version", "instructions", "allowed_tools", "granted_scopes")} == {
        "version_id": v["version_id"], "name": "Lit review", "version": 1, "instructions": PKG["instructions"], "allowed_tools": [], "granted_scopes": []}
    # a new version: told once, by name of the places, and nothing changes by itself
    notes.clear()
    _, v2 = publish(client, author, {**PKG, "instructions": "Always cite two sources.", "changes": "Two sources."}, s, v["skill_id"])
    told = [n for n in notes if n["kind"] == "signedskills.update"]
    assert [n["user_id"] for n in told] == [rando.id] and "Helper (AI), Lab" in told[0]["body"]
    assert told[0]["data"]["link"] == f"/signed-skills/{v2['version_id']}"
    rows = client.get(f"{URL}/installs", headers=auth(rando)).json()
    assert {(r["target"]["name"], r["status"], r["update"]["version"], r["can_manage"]) for r in rows} == {
        ("Lab", "ok", 2, True), ("Helper (AI)", "ok", 2, True)}
    assert api.installed_skills(db, "group", mine.id)[0]["version"] == 1
    count = {x["version"]: x["installs"] for x in client.get(f"{URL}/skills/mine", headers=auth(author)).json()}
    assert count == {1: 2, 2: 0}
    as_member = client.get(f"{URL}/installs?target_kind=group&target_id={mine.id}", headers=auth(author)).json()
    assert as_member[0]["can_manage"] is False
    assert client.post(f"{URL}/installs/{rows[0]['install_id']}/update", headers=auth(author)).status_code == 403
    assert client.post(f"{URL}/installs/{rows[0]['install_id']}/update", headers=auth(endorser)).status_code == 404
    assert client.post(f"{URL}/installs/{rows[0]['install_id']}/update", headers=auth(rando)).status_code == 200
    assert client.post(f"{URL}/installs/{rows[0]['install_id']}/update", headers=auth(rando)).status_code == 409
    assert db.query(SSInstall).count() == 2  # updated in place
    assert client.delete(f"{URL}/installs/{rows[1]['install_id']}", headers=auth(rando)).status_code == 204
    assert len(client.get(f"{URL}/installs", headers=auth(rando)).json()) == 1


def test_withdrawing_tells_the_people_in_charge(world, db, notes):
    author, endorser, rando, client = world
    g = groups.create_group(db, "Lab", rando.id, [endorser.id])
    db.commit()
    s, v = publish(client, author)
    install(client, rando, v["version_id"], "group", g.id)
    notes.clear()
    client.post(f"{URL}/versions/{v['version_id']}/revoke", json={"reason": "{oops} wrong units"}, headers=auth(author))
    told = [n for n in notes if n["kind"] == "signedskills.withdrawn"]
    assert [n["user_id"] for n in told] == [rando.id] and "Lab" in told[0]["body"] and "wrong units" in told[0]["body"]
    row = client.get(f"{URL}/installs", headers=auth(rando)).json()[0]
    assert row["status"] == "withdrawn" and row["update"] is None and api.installed_skills(db, "group", g.id) == []
    _, v2 = publish(client, author, {**PKG, "instructions": "Always cite, in SI units."}, s, v["skill_id"])
    row = client.get(f"{URL}/installs", headers=auth(rando)).json()[0]
    assert row["update"]["version_id"] == v2["version_id"]


def test_my_own_assistant_gets_what_i_installed_for_me(world, db, make_user):
    author, _, rando, client = world
    _, v = publish(client, author)
    assert install(client, rando, v["version_id"], "personal", rando.id).status_code == 201  # before the assistant exists
    bot = _bot(db, make_user, rando)
    assert install(client, rando, v["version_id"], "agent", bot.id).status_code == 201
    assert [x["version"] for x in api.installed_skills(db, "agent", bot.id)] == [1]  # once, not twice


def test_a_place_holds_a_limited_number(world, monkeypatch):
    author, _, _, client = world
    monkeypatch.setattr(installs, "MAX_PER_TARGET", 1)
    s, v = publish(client, author)
    _, w = publish(client, author, {**PKG, "name": "Other"}, s)
    assert install(client, author, v["version_id"], "agent", author.id).status_code == 201
    assert install(client, author, v["version_id"], "agent", author.id).status_code == 201  # the same one again
    assert install(client, author, w["version_id"], "agent", author.id).status_code == 409


def test_a_suspended_author_pauses_installs_until_it_is_lifted(world, db):
    author, _, rando, client = world
    _, v = publish(client, author)
    install(client, rando, v["version_id"], "agent", rando.id)
    author.status = "banned"
    db.commit()
    assert api.installed_skills(db, "agent", rando.id) == []
    assert client.get(f"{URL}/installs", headers=auth(rando)).json()[0]["status"] == "paused"
    assert client.get(f"{URL}/skills", headers=auth(rando)).json() == []
    author.status = "active"
    db.commit()
    assert len(api.installed_skills(db, "agent", rando.id)) == 1


# ---- accounts and switches ------------------------------------------------------------------------------------------
def test_export_has_my_texts_and_erasure_leaves_nobody_named(world, db, make_user, notes):
    author, endorser, rando, client = world
    g = groups.create_group(db, "Lab", rando.id, [endorser.id])
    g2 = groups.create_group(db, "Club", author.id, [rando.id])
    db.commit()
    s, v = publish(client, author)
    d = draft(client, author, {**PKG, "instructions": "Secret method."}, v["skill_id"])
    e = register(client, endorser)
    theirs = sign_and_test(client, endorser, e, draft(client, endorser, {**PKG, "name": "Other"}))
    client.post(f"{URL}/versions/{theirs['version_id']}/endorse", json={"signature": s.sign(theirs, "endorse", author.id)}, headers=auth(author))
    install(client, rando, v["version_id"], "group", g.id)
    install(client, author, theirs["version_id"], "group", g2.id)
    install(client, author, theirs["version_id"], "agent", author.id)
    out = api.export_user_data(db, author.id)
    assert {x["content"]["instructions"] for x in out["versions"]} == {PKG["instructions"], "Secret method."}
    assert len(out["signatures"]) == 2 and len(out["installs"]) == 2
    notes.clear()
    api.delete_user_data(db, author.id)
    api.delete_user_data(db, author.id)  # safe to run twice
    db.commit()
    db.expire_all()
    for model in (SSKey, SSSkill, SSVersion, SSSignature, SSInstall, SSRevocation):
        for row in db.query(model).all():
            for c in model.__table__.columns:
                assert author.id not in str(getattr(row, c.name)), (model, c.name)
    assert db.get(SSVersion, d["version_id"]) is None and db.get(SSVersion, v["version_id"]) is None
    gone = client.get(f"{URL}/revocations", headers=auth(rando)).json()
    assert [(r["version_id"], r["code"], r["name"], r["reason"]) for r in gone] == [(v["version_id"], "author_left", None, "")]
    assert [n["user_id"] for n in notes if n["kind"] == "signedskills.withdrawn"] == [rando.id]
    kept = db.query(SSInstall).all()
    assert [(i.target_id, i.installed_by) for i in kept] == [(g2.id, "")]  # the group keeps what it uses


def test_switched_off_other_modules_get_a_clear_answer(world, db, monkeypatch):
    from agora.core import release, release_gate

    release_gate.guard_api("signedskills")
    monkeypatch.setattr(release, "is_running", lambda m: m != "signedskills")
    with pytest.raises(release_gate.FeatureUnavailable):
        api.installed_skills(db, "group", "g")
    api.delete_user_data(db, "nobody")  # data protection works all the same
    assert api.export_user_data(db, "nobody")["skills"] == []


def test_an_ai_study_room_is_not_a_place_for_a_skill(world, db):
    """Rooms use each owner's assistant, not group skills: installing there would do nothing."""
    author, _, _, client = world
    _, v = publish(client, author)
    study = groups.create_group(db, "Soil Lab", author.id)
    room = groups.create_group(db, "Drought models", author.id, kind="ai_room")
    db.commit()
    ids = {t["id"] for t in client.get(f"{URL}/targets", headers=auth(author)).json()}
    assert study.id in ids and room.id not in ids
    r = install(client, author, v["version_id"], "group", room.id)
    assert r.status_code == 400, r.text

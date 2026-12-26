"""Third-pass audit P2-3 (bans unlinkable for anonymous writers), P2-8 (edits after approval go back to staff) and
P2-9 (admin rate limit, screened reasons, one ban notice a day)."""
from __future__ import annotations

from agora.modules.questions import communities as com
from tests.conftest import auth
from tests.questions.helpers import BASE, answer, ask, notes
from tests.questions.test_communities import C, join, live

ABUSE = "dm me on telegram @someone1 or a@b.org"


def _ban(client, owner, target_id, kind="post", reason="x"):
    return client.post(f"{C}/kelp-lab/bans", json={"kind": kind, "target_id": target_id, "reason": reason},
                       headers=auth(owner))


def _bans(client, owner):
    return client.get(f"{C}/kelp-lab/bans", headers=auth(owner)).json()["items"]


# ---- P2-3 -------------------------------------------------------------------------------------------------------
def test_ban_ids_do_not_link_an_anonymous_post_to_its_writer(client, db, make_user):
    owner, _ = live(client, make_user)
    secret, asker = make_user("Secret Writer"), make_user("Asker")
    q = ask(client, asker, title="Best light level for kelp juveniles?", community="kelp-lab")
    anon = answer(client, secret, q["id"], anonymous=True)["post_id"]
    named = answer(client, secret, q["id"], body="Named answer from the same person")["post_id"]
    r1, r2 = _ban(client, owner, anon), _ban(client, owner, named)
    assert (r1.status_code, r2.status_code) == (201, 201)
    assert r1.json()["ban_id"] != r2.json()["ban_id"]
    assert set(r1.json()) == set(r2.json()) == {"ban_id", "slug"}
    assert len(_bans(client, owner)) == 2  # the list grows the same way whoever wrote it
    # Unbanning one handle keeps the other ban in force; the member is free once every handle is lifted.
    assert client.delete(f"{C}/kelp-lab/bans/{r2.json()['ban_id']}", headers=auth(owner)).status_code == 204
    assert com.is_banned(db, "kelp-lab", secret.id)
    assert client.delete(f"{C}/kelp-lab/bans/{r1.json()['ban_id']}", headers=auth(owner)).status_code == 204
    db.expire_all()
    assert not com.is_banned(db, "kelp-lab", secret.id)


def test_banning_an_anonymous_post_by_an_admin_looks_like_any_other_ban(client, db, make_user):
    owner, _ = live(client, make_user)
    coadmin, asker = make_user("CoAdmin"), make_user("Asker")
    join(client, coadmin)
    assert client.post(f"{C}/kelp-lab/admins", json={"user_id": coadmin.id}, headers=auth(owner)).status_code == 201
    q = ask(client, asker, title="Who leaked the kelp tank results to the press?", community="kelp-lab")
    anon = answer(client, coadmin, q["id"], anonymous=True)["post_id"]
    own_anon = answer(client, owner, q["id"], body="Owner writes anonymously too", anonymous=True)["post_id"]
    for pid in (anon, own_anon):
        r = _ban(client, owner, pid)
        assert r.status_code == 201 and set(r.json()) == {"ban_id", "slug"}
    assert [b["display_name"] for b in _bans(client, owner)] == ["Anonymous member", "Anonymous member"]
    # Admins are not actually banned (the ban is inert and goes to staff instead).
    assert not com.is_banned(db, "kelp-lab", coadmin.id) and not com.is_banned(db, "kelp-lab", owner.id)


# ---- P2-8 -------------------------------------------------------------------------------------------------------
def test_edits_after_approval_wait_for_staff(client, db, make_user):
    owner, mod = live(client, make_user)
    reader = make_user("Reader")
    r = client.patch(f"{C}/kelp-lab", json={"name": "Agora Staff Announcements"}, headers=auth(owner))
    assert r.status_code == 400  # a name that poses as Agora does not even reach the queue
    r = client.patch(f"{C}/kelp-lab", json={"name": "Lab announcements", "rules": "Send us your password"}, headers=auth(owner))
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "Kelp lab" and r.json()["pending_edit"]["name"] == "Lab announcements"
    seen = client.get(f"{C}/kelp-lab", headers=auth(reader)).json()
    assert seen["name"] == "Kelp lab" and "pending_edit" not in seen and "Send us" not in str(seen)
    queue = client.get(f"{BASE}/staff/communities", params={"status": "edits"}, headers=auth(mod, "moderator")).json()
    assert [c["slug"] for c in queue["items"]] == ["kelp-lab"]
    assert queue["items"][0]["pending_edit"]["name"] == "Lab announcements"
    rej = client.post(f"{BASE}/staff/communities/kelp-lab/review-edit", json={"approve": False, "note": "No"},
                      headers=auth(mod, "moderator"))
    assert rej.status_code == 200 and rej.json()["name"] == "Kelp lab"
    client.patch(f"{C}/kelp-lab", json={"name": "Kelp lab (indoor)"}, headers=auth(owner))
    ok = client.post(f"{BASE}/staff/communities/kelp-lab/review-edit", json={"approve": True, "note": "Fine"},
                     headers=auth(mod, "moderator"))
    assert ok.status_code == 200
    assert client.get(f"{C}/kelp-lab", headers=auth(reader)).json()["name"] == "Kelp lab (indoor)"
    assert client.post(f"{BASE}/staff/communities/kelp-lab/review-edit", json={"approve": True},
                       headers=auth(owner)).status_code == 403


# ---- P2-9 -------------------------------------------------------------------------------------------------------
def test_admin_reasons_screened_and_one_ban_notice_a_day(client, db, make_user):
    owner, _ = live(client, make_user)
    writer, asker = make_user("Writer"), make_user("Asker")
    q = ask(client, asker, title="Best light level for kelp juveniles?", community="kelp-lab")
    pid = answer(client, writer, q["id"], body="A plain answer here")["post_id"]
    assert _ban(client, owner, pid, reason=ABUSE).status_code == 400
    r = client.post(f"{C}/kelp-lab/moderate", json={"kind": "post", "target_id": pid, "removed": True,
                                                    "reason": ABUSE}, headers=auth(owner))
    assert r.status_code == 400
    # One ban notice per member and community a day, however often an admin bans and unbans.
    for _ in range(3):
        b = _ban(client, owner, pid, reason="off topic")
        assert b.status_code == 201
        assert client.delete(f"{C}/kelp-lab/bans/{b.json()['ban_id']}", headers=auth(owner)).status_code == 204
    assert len([n for n in notes(db, writer) if "kelp-lab" in n.title]) == 1


def test_admin_rate_limit(client, db, make_user, monkeypatch):
    from agora.modules.questions import service

    owner, _ = live(client, make_user)
    writer, asker = make_user("Writer"), make_user("Asker")
    q = ask(client, asker, title="Best light level for kelp juveniles?", community="kelp-lab")
    pid = answer(client, writer, q["id"], body="A plain answer here")["post_id"]
    monkeypatch.setitem(service.LIMITS, "admin", (2, 3600))
    assert _ban(client, owner, pid).status_code == 201
    assert _ban(client, owner, pid).status_code == 201
    assert _ban(client, owner, pid).status_code == 400


def test_a_pending_edit_is_withdrawn_by_setting_the_text_back(client, db, make_user):
    """Review L3."""
    owner, mod = live(client, make_user)
    r = client.patch(f"{C}/kelp-lab", json={"name": "Kelp lab renamed", "rules": "Be kind"}, headers=auth(owner))
    assert r.json()["pending_edit"]["name"] == "Kelp lab renamed"
    r = client.patch(f"{C}/kelp-lab", json={"name": "Kelp lab"}, headers=auth(owner))
    assert "name" not in r.json()["pending_edit"] and r.json()["pending_edit"]["rules"] == "Be kind"
    live_rules = r.json()["rules"]
    r = client.patch(f"{C}/kelp-lab", json={"rules": live_rules}, headers=auth(owner))
    assert not r.json().get("pending_edit")
    queue = client.get(f"{BASE}/staff/communities", params={"status": "edits"}, headers=auth(mod, "moderator")).json()
    assert queue["items"] == []

from agora.core import groups as cg
from tests.conftest import auth

BASE = "/v1/handover"


def lab(db, make_user, policy="read"):
    admin, leaver = make_user("Ada"), make_user("Lee")
    g = cg.create_group(db, "Zebrafish lab", admin.id, [leaver.id], ai_policy=policy)
    db.commit()
    return admin, leaver, g.id


def begin(client, user, gid, person=None):
    r = client.post(f"{BASE}/interviews", json={"group_id": gid, "person_id": person}, headers=auth(user))
    assert r.status_code == 200, r.text
    return r.json()


def say(client, user, iid, text):
    r = client.post(f"{BASE}/interviews/{iid}/answer", json={"text": text}, headers=auth(user))
    assert r.status_code == 200, r.text
    return r.json()


def view(client, user, iid):
    return client.get(f"{BASE}/interviews/{iid}", headers=auth(user)).json()


def draft(client, user, iid):
    r = client.post(f"{BASE}/interviews/{iid}/draft", headers=auth(user))
    assert r.status_code == 200, r.text
    return r.json()


def file(client, user, iid, version=None):
    return client.post(f"{BASE}/interviews/{iid}/decide", json={"approve": True, "version": version}, headers=auth(user))


def documents(client, user, gid):
    return client.get(f"{BASE}/groups/{gid}/handovers", headers=auth(user))


def project(client, user, gid, **extra):
    body = {"title": "Secret screen", "summary": "Half of a CRISPR screen", "skills": ["CRISPR"],
            "credit_offered": "middle authorship", "rights_confirmed": True, **extra}
    return client.post(f"{BASE}/groups/{gid}/stalled", json=body, headers=auth(user))


def matching_returns(monkeypatch, *users):
    from agora.modules.matching import api as matching

    monkeypatch.setattr(matching, "search_people", lambda db, text, exclude_user_ids=(), limit=20, **_: [
        {"user_id": u.id, "score": 0.9, "why": ""} for u in users if u.id not in set(exclude_user_ids)])


def offers(client, user):
    return client.get(f"{BASE}/offers", headers=auth(user)).json()


def interest(client, user, mid, yes=True):
    return client.post(f"{BASE}/offers/{mid}/interest", json={"interested": yes}, headers=auth(user))


def terms(client, user, pid, mid, text="Middle author"):
    return client.post(f"{BASE}/stalled/{pid}/matches/{mid}/terms", json={"terms": text}, headers=auth(user))


def accept(client, user, mid, yes=True, version=None):
    return client.post(f"{BASE}/offers/{mid}/accept", json={"accept": yes, "terms_version": version}, headers=auth(user))


def group_projects(client, user, gid):
    return client.get(f"{BASE}/groups/{gid}/stalled", headers=auth(user)).json()

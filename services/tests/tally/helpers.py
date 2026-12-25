"""A small world: an asker and n groups that match the question, old enough to be asked."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from agora.core import groups as cg
from agora.core.models import Group, GroupMember
from agora.modules.tally import releases, rules
from tests.conftest import auth

DESC = "western blot antibody protein quantification lab"
Q = "Has anyone tried the western blot antibody protocol on frozen tissue?"


def old(db, *group_ids, days=30):
    """These groups and their members have been there for a while."""
    then = datetime.now(UTC) - timedelta(days=days)
    for gid in group_ids:
        db.get(Group, gid).created_at = then
        for m in db.query(GroupMember).filter_by(group_id=gid):
            m.joined_at = then
    db.commit()


def group(db, name, admin, description=DESC, ai_policy="read", **kw):
    gid = cg.create_group(db, name, admin.id, description=description, ai_policy=ai_policy, **kw).id
    old(db, gid)
    return gid


def world(db, make_user, n=4):
    asker = make_user("Asker Person")
    members = [make_user(f"Member Number{i}") for i in range(n)]
    gids = [group(db, f"Lab {i}", m) for i, m in enumerate(members)]
    group(db, "Astro", make_user("astro"), "galaxy telescope spectra cosmology")
    return asker, members, gids


def tick(db, days: float = 0):
    """The worker job, `days` after now."""
    db.expire_all()
    releases.tick(db, datetime.now(UTC) + timedelta(days=days))
    db.commit()


def ask(client, db, asker, text=Q, send=True, **body):
    r = client.post("/v1/tally/questions", json={"text": text, **body}, headers=auth(asker))
    assert r.status_code == 200, r.text
    if send:
        tick(db)
    return r.json()["id"]


def inbox(client, user, gid):
    r = client.get(f"/v1/tally/groups/{gid}/inbox", headers=auth(user))
    assert r.status_code == 200, r.text
    return r.json()


def respond(client, user, gid, expect=200, **body):
    d = inbox(client, user, gid)[0]
    r = client.post(f"/v1/tally/inbox/{d['id']}/respond", json=body, headers=auth(user))
    assert r.status_code == expect, r.text
    return r.json()


def view(client, asker, qid):
    r = client.get(f"/v1/tally/questions/{qid}", headers=auth(asker))
    assert r.status_code == 200, r.text
    return r.json()


FAILED = {"choice": "answer", "tried": True, "outcome": "could_not_reproduce"}
COUNT = {"choice": "count"}
assert rules.MIN_K == 3

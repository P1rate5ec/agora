"""A small world: a junior researcher, their supervisor, and advisers with one tie each (only "clean" has none)."""
from datetime import UTC, datetime

import pytest

from agora.core.models import GroupMember
from agora.modules.integrations.models import IntegrationWork
from agora.modules.outsideear import timing
from agora.modules.profile.models import Persona, Profile
from tests.conftest import auth

SITUATION = "My supervisor wants to move me off my first-author paper and give it to a new postdoc."
TOPICS = "authorship disputes and supervisor conflict"


def _setup(db, user, pen, stage="", checked=False):
    db.add(Persona(user_id=user.id, pen_name=pen, enabled=True, show_badges=[], career_verified=checked))
    db.add(Profile(user_id=user.id, career_stage=stage))
    db.commit()


def _work(db, user, doi, keys=()):
    db.add(IntegrationWork(user_id=user.id, source="openalex", external_id=f"W{user.id}{doi}", doi=doi, title="t",
                           coauthor_keys=list(keys), created_at=datetime.now(UTC)))
    db.commit()


@pytest.fixture
def no_delay(monkeypatch):
    """Deliver at once: the random delays have their own tests."""
    for name in ("OFFER_DELAY", "NUDGE_DELAY", "SHOW_DELAY", "END_DELAY"):
        monkeypatch.setattr(timing, name, (0, 0))


@pytest.fixture
def world(db, make_user, client, monkeypatch, no_delay):
    req = make_user("Junior Person", email="junior@uni-a.edu", orcid="0000-0000-0000-0001")
    _setup(db, req, "SmallFinch", "phd_student")
    boss = make_user("Big Boss", email="boss@uni-boss.edu", orcid="0000-0000-0000-0002")
    names = ["clean", "group", "conn", "coauthor", "samedomain", "bossdomain", "bosscoauthor"]
    emails = {"samedomain": "x@uni-a.edu", "bossdomain": "y@uni-boss.edu"}
    adv = {}
    for n in names:
        u = make_user(f"Senior {n}", email=emails.get(n, f"{n}@inst-{n}.org"))
        _setup(db, u, f"Pen{n}", "faculty", checked=True)
        r = client.put("/v1/outsideear/adviser", json={"topics": ["authorship disputes", "lab management"],
                                                         "monthly_capacity": 20}, headers=auth(u))
        assert r.status_code == 200, r.text
        adv[n] = u
    db.add(GroupMember(group_id="g", user_id=req.id))
    db.add(GroupMember(group_id="g", user_id=adv["group"].id))
    db.commit()
    _work(db, adv["coauthor"], "10.1/shared")
    _work(db, req, "10.1/shared")
    _work(db, adv["bosscoauthor"], "10.1/b", keys=["https://orcid.org/0000-0000-0000-0002"])
    from agora.modules.requests import api as req_api

    real = req_api.connections_of
    monkeypatch.setattr(req_api, "connections_of",
                        lambda db_, uid: [adv["conn"].id] if uid == req.id else ([req.id] if uid == adv["conn"].id else real(db_, uid)))
    return {"req": req, "boss": boss, "adv": adv}


def _ask(client, w, parties=("boss@uni-boss.edu",)):
    r = client.post("/v1/outsideear/requests", json={"situation": SITUATION, "topics": TOPICS,
                                                     "named_parties": list(parties)}, headers=auth(w["req"]))
    assert r.status_code == 201, r.text
    return r.json()


def _offered(client, w):
    return {n for n, u in w["adv"].items() if client.get("/v1/outsideear/offers", headers=auth(u)).json()}


def _match(client, w, **ask):
    """Ask and let the untied adviser accept. Returns (conversation id, adviser)."""
    _ask(client, w, **ask)
    clean = w["adv"]["clean"]
    off = client.get("/v1/outsideear/offers", headers=auth(clean)).json()[0]
    r = client.post(f"/v1/outsideear/offers/{off['offer_id']}/respond", json={"accept": True}, headers=auth(clean))
    assert r.status_code == 200, r.text
    return r.json()["conversation_id"], clean


def notices(db, user):
    from agora.modules.notifications.models import NotificationItem

    db.expire_all()
    return [n for n in db.query(NotificationItem).filter_by(user_id=user.id) if n.kind.startswith("outsideear")]

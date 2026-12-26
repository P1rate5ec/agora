"""People who blocked each other do not reach each other through a lab."""
from __future__ import annotations

from sqlalchemy import select

from agora.modules.notifications.models import NotificationItem
from tests.conftest import auth


def _told(db, user):
    db.expire_all()
    return [n.kind for n in db.scalars(select(NotificationItem).where(NotificationItem.user_id == user.id))]


def _block(w, who, whom):
    assert w.client.post(f"/v1/moderation/blocks/{whom.id}", headers=auth(who)).status_code == 201


def test_a_lab_whose_only_expert_is_blocked_takes_no_request(w):
    _block(w, w.expert, w.member)
    r = w.post(f"/labs/{w.lab['id']}/engagements", {"group_id": w.group.id, "goal": "Better QA"})
    assert r.status_code == 403 and "Choose another lab" in r.json()["detail"] and "block" not in r.text
    assert "ftlabs.requested" not in _told(w.db, w.expert)


def test_a_colleague_answers_and_the_blocked_expert_hears_nothing(w):
    second = w.make_user("Second Expert")
    w.ok(w.post(f"/labs/{w.lab['id']}/staff", {"user_id": second.id, "title": "expert"}, w.admin_h))
    _block(w, w.member, w.expert)
    w.request()
    assert "ftlabs.requested" in _told(w.db, second) and "ftlabs.requested" not in _told(w.db, w.expert)

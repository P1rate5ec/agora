"""One author with a proven paper and its open desk (AI on, no approval step), and a fake paper lookup."""
from __future__ import annotations

import pytest
from sqlalchemy import select

from agora.modules.notifications.models import NotificationItem
from tests.conftest import auth

DOI = "10.1234/abc.2020"
PAPER = {"title": "Cold plasma sterilisation of seeds", "abstract": "We treat wheat seeds with cold plasma to reduce fungal load.",
         "authors": ["A. Author"], "year": 2020, "doi": DOI, "arxiv_id": None, "url": "https://doi.org/" + DOI}
PRIVATE_BODY = "Use a 13.56 MHz generator at 40 W with argon flow of 2 litres per minute for exactly ninety seconds."


def notices(db) -> list[dict]:
    """Delivered notifications (event_log no longer keeps notification data, by design)."""
    rows = db.execute(select(NotificationItem).order_by(NotificationItem.created_at)).scalars()
    return [{"user_id": n.user_id, "kind": n.kind, "data": n.data or {}} for n in rows]


@pytest.fixture(autouse=True)
def fake_integrations(monkeypatch):
    from agora.modules.integrations import api as integ
    monkeypatch.setattr(integ, "resolve_paper", lambda ident: dict(PAPER) if "abc" in ident else None)
    monkeypatch.setattr(integ, "works_for", lambda db, uid: [{"doi": DOI, "unverified": False}] if getattr(integ, "_mine", None) == uid else [])
    return integ


@pytest.fixture
def author(make_user, fake_integrations):
    u = make_user("Dr Author")
    fake_integrations._mine = u.id
    return u


@pytest.fixture
def desk(client, author):
    r = client.post("/v1/frontdesk/desks", json={"identifier": DOI, "ai_answers": True}, headers=auth(author))
    assert r.status_code == 201, r.text
    # the approval queue has its own tests: here the AI answers readers from the first question
    r = client.patch(f"/v1/frontdesk/desks/{r.json()['id']}", headers=auth(author), json={"approve_first": 0})
    return r.json()


def add_note(client, author, desk, title, body, quotable=False):
    r = client.post(f"/v1/frontdesk/desks/{desk['id']}/notes", headers=auth(author),
                    json={"title": title, "body": body, "kind": "protocol", "quotable": quotable})
    assert r.status_code == 201, r.text
    return r.json()

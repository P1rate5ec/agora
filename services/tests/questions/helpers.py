"""Shared helpers for the Questions tests."""
from __future__ import annotations

from sqlalchemy import select

from tests.conftest import auth

BASE = "/v1/questions"


def teen(make_user, name: str = "Teen"):
    return make_user(name, age_checked=True, adult_confirmed=False)


def connect(db, a, b) -> None:
    from agora.modules.requests.models import Connection

    x, y = sorted((a.id, b.id))
    db.add(Connection(user_a=x, user_b=y))
    db.commit()


def set_fields(db, user, fields: list[str]) -> None:
    from agora.modules.profile.models import Profile

    db.add(Profile(user_id=user.id, display_name=user.display_name, fields=fields))
    db.commit()


def ask(client, user, title: str = "How do you stop kelp from bleaching in tanks?", expect: int = 201, **kw) -> dict:
    body = {"title": title, "body": kw.pop("body", "Our cultures bleach after a week at 18C."), **kw}
    r = client.post(BASE, json=body, headers=auth(user))
    assert r.status_code == expect, r.text
    return r.json()


def answer(client, user, qid: str, body: str = "Drop the light to 40 umol and add iodine.", expect: int = 201,
           **kw) -> dict:
    r = client.post(f"{BASE}/{qid}/posts", json={"body": body, **kw}, headers=auth(user))
    assert r.status_code == expect, r.text
    return r.json()


def get(client, user, qid: str, expect: int = 200) -> dict:
    r = client.get(f"{BASE}/{qid}", headers=auth(user))
    assert r.status_code == expect, r.text
    return r.json()


def listing(client, user, **params) -> list[dict]:
    r = client.get(BASE, params=params, headers=auth(user))
    assert r.status_code == 200, r.text
    return r.json()["items"]


def notes(db, user, kind_prefix: str = "questions.") -> list:
    from agora.modules.notifications.models import NotificationItem

    db.expire_all()
    return list(db.scalars(select(NotificationItem).where(NotificationItem.user_id == user.id,
                                                          NotificationItem.kind.like(kind_prefix + "%"))))

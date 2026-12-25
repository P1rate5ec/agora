from datetime import timedelta

import pytest

from agora.core.ids import utcnow
from agora.modules.favorloops import api, service

NOTE = "Reviewed my statistics code and found the off-by-one that blocked the whole analysis, saved days."
TOPICS = [("statistics code review python", "stats", "code_review"),
          ("proofreading latex thesis chapter", "latex", "proofreading"),
          ("compute gpu hours training", "gpu", "compute"),
          ("confocal microscope booking session", "confocal", "instrument_time")]


@pytest.fixture
def add(db):
    def _add(user, kind, topic=0, **over):
        title, tag, cat = TOPICS[topic]
        data = {"title": title, "description": title, "tags": [tag], "hours": 1, "category": cat} | over
        return service.create_item(db, user.id, kind, data.pop("category"), data.pop("title"), **data)

    return _add


@pytest.fixture
def ring(db, make_user, add):
    """n people where each offers what the next one needs: exactly one loop of n. Returns (members, loop id)."""

    def _ring(n=3):
        people = [make_user(f"Member {chr(65 + i)}") for i in range(n)]
        for i, u in enumerate(people):
            add(u, "offer", i)
            add(u, "need", (i - 1) % n)
        db.commit()
        ids = api.find_loops(db)
        db.commit()
        assert len(ids) == 1
        return people, ids[0]

    return _ring


@pytest.fixture
def active(db, ring):
    def _active(n=3):
        people, lid = ring(n)
        for u in people:
            service.respond(db, lid, u.id, True)
        db.commit()
        return people, lid

    return _active


@pytest.fixture
def later():
    return lambda days: utcnow() + timedelta(days=days)

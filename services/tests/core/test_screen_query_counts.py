"""Every call a main screen makes runs a fixed number of SQL statements: 40 rows cost what 8 rows cost.

The calls are the ones the load tools measure (scripts/load/screens.py), so a call added there is covered here at once.
A lookup per row (a profile, a block check, a membership for each item) shows up as a count that grows."""
from __future__ import annotations

import runpy
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from sqlalchemy import event

from agora.core import db as core_db
from agora.core import groups as core
from agora.core.ids import utcnow
from tests.conftest import auth

SCREENS: dict[str, list[str]] = runpy.run_path(
    str(Path(__file__).resolve().parents[3] / "scripts/load/screens.py"))["SCREENS"]
SMALL, LARGE = 8, 40
SLACK = 3  # a list that fills one more batch or page; never a statement per row
CEILING = 100  # no single call of a main screen may need more than this, however short its lists are


@contextmanager
def _counting() -> Iterator[list[str]]:
    seen: list[str] = []

    def on(_conn, _cursor, statement, _params, _context, _many):
        seen.append(" ".join(statement.split())[:160])

    engine = core_db.get_engine()
    event.listen(engine, "before_cursor_execute", on)
    try:
        yield seen
    finally:
        event.remove(engine, "before_cursor_execute", on)


@pytest.fixture(autouse=True)
def _no_rate_limits(monkeypatch):
    from agora.core import http

    async def always(*_a, **_k):
        return True

    monkeypatch.setattr(http, "allow_async", always)


def _world(db, make_user, social, n: int) -> dict[str, str]:
    """A member with `n` of everything a screen lists, each from a different person."""
    from agora.core.notify import notify
    from agora.modules.avatars.models import AvatarsAvatar
    from agora.modules.feed.models import FeedPost
    from agora.modules.integrations.models import IntegrationConnection, IntegrationWork
    from agora.modules.matching import fingerprint
    from agora.modules.matching.models import Saved
    from agora.modules.moderation.models import Block
    from agora.modules.profile.models import Profile
    from agora.modules.questions.models import (
        Question,
        QuestionCommunity,
        QuestionCommunityJoin,
        QuestionPost,
    )
    from agora.modules.requests.models import Connection, ConnectRequest, Interview, pair_key

    def person(i: int, kind: str):
        u = make_user(f"Kelp {kind} {i:02d}", age_checked=True, orcid=f"0000-{n:04d}-{len(kind):04d}-{i:04d}")
        db.add(Profile(user_id=u.id, display_name=u.display_name, fields=["Marine biology"], methods=["qPCR"],
                       topics=["kelp"], bio="I study kelp forests", career_stage="postdoc", goals=["collaborator"],
                       languages=["English"], visibility={"fields": ["public", "matches"][i % 2]}))
        db.add(AvatarsAvatar(user_id=u.id, mode="photo", photo=b"x", photo_visibility=["public", "matches"][i % 2]))
        db.add(IntegrationConnection(user_id=u.id, source="orcid", account_id=u.orcid, consent_at=utcnow(),
                                     unverified=False))
        return u

    me = person(0, "viewer")
    friends, askers, strangers, authors, saved, labmates = (
        [person(i, k) for i in range(n)] for k in ("friend", "asker", "stranger_", "author___", "saved_____", "colleague__"))

    def work(owner, i: int, *co: str) -> None:
        db.add(IntegrationWork(user_id=owner.id, source="orcid", external_id=f"w{i}", title="Kelp forests and qPCR",
                               abstract="We measure kelp.", year=2024, topics=[{"name": "kelp", "field": "Marine biology"}],
                               coauthor_keys=[owner.orcid, *co], unverified=False))

    work(me, 0, "shared-coauthor", *(u.orcid for u in labmates))
    for i, u in enumerate([*strangers, *saved]):
        work(u, i, "shared-coauthor")
    for u in friends:
        a, b = sorted((me.id, u.id))
        req = ConnectRequest(from_user_id=me.id, to_user_id=u.id, note="", status="accepted")
        db.add(req)
        db.flush()
        db.add(Connection(user_a=a, user_b=b, request_id=req.id))
        db.add(Interview(kind="pair", request_id=req.id, participant_ids=[me.id, u.id], conversation_id=f"c{u.id}",
                         rate_due_at=utcnow()))
        social.follow(me.mastodon_account_id, u.mastodon_account_id)
    for u in askers[: n // 2]:
        db.add(ConnectRequest(from_user_id=u.id, to_user_id=me.id, note="hello", pair_key=pair_key(u.id, me.id)))
        notify(db, me.id, "connect_request", "New connect request", "hello", {"from_user_id": u.id})
    for u in askers[n // 2:]:
        db.add(ConnectRequest(from_user_id=me.id, to_user_id=u.id, note="hello", pair_key=pair_key(u.id, me.id)))
    for u in saved:
        db.add(Saved(user_id=me.id, other_id=u.id))
        db.add(Block(blocker_id=me.id, blocked_id=make_user("Blocked").id))
    for i, u in enumerate([*friends, *authors, *labmates]):
        sid = social.post_status(u.mastodon_account_id, f"Kelp note {i}")
        social.statuses[-1]["created_at"] = utcnow().isoformat()
        db.add(FeedPost(status_id=sid, account_id=u.mastodon_account_id, user_id=u.id, text=f"Kelp note {i}",
                        posted_at=utcnow()))
    groups = [core.create_group(db, f"Kelp lab {i}", me.id, [friends[i].id, strangers[i].id]) for i in range(n)]
    for i in range(n):  # listed groups of others, and discussions to join
        g = core.create_group(db, f"Kelp club {i}", strangers[i].id, [])
        g.meta = {"visibility": "public"}
        d = core.create_group(db, f"Kelp talk {i}", authors[i].id, [], kind="discuss")
        d.meta = {"status_id": f"s{n}-{i}", "author_account_id": authors[i].mastodon_account_id}
    for u in friends[:n - 2]:
        core.add_member(db, groups[0].id, u.id) if not core.is_member(db, groups[0].id, u.id) else None
    asked = []
    for i, u in enumerate(authors):
        db.add(QuestionCommunity(slug=f"kelp-{n}-{i}", name=f"Kelp {i}", status="approved", fields=["Marine biology"],
                                 created_by=u.id))
        db.add(QuestionCommunityJoin(slug=f"kelp-{n}-{i}", user_id=me.id))
        q = Question(author_id=u.id, title=f"How does kelp grow {i}?", body="kelp", fields=["Marine biology"], tags=["kelp"],
                     community=f"kelp-{n}-{i}", last_activity_at=utcnow())
        db.add(q)
        asked.append(q)
    db.flush()
    for u in labmates:
        db.add(QuestionPost(question_id=asked[0].id, author_id=u.id, body="Slowly."))
    db.flush()
    for u in [me, *friends, *askers, *strangers, *authors, *saved, *labmates]:
        fingerprint.refresh(db, u.id)
    db.commit()
    ids = [u.id for part in (friends, askers, strangers, authors) for u in part]
    return {"me": me.id, "other": friends[0].id, "group": groups[0].id, "question": asked[0].id, "word": "kelp",
            "ids": ",".join(ids[: 2 * n])}


def _measure(client, world: dict[str, str]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    headers = auth(world["me"])
    for path in dict.fromkeys(p for paths in SCREENS.values() for p in paths):
        url = path.format(**world)
        client.get(url, headers=headers)  # the first call may fill per-process caches
        with _counting() as seen:
            r = client.get(url, headers=headers)
        assert r.status_code == 200, (path, r.text)
        out[path] = list(seen)
    return out


def test_no_screen_call_grows_with_its_list(db, client, make_user, social):
    small = _measure(client, _world(db, make_user, social, SMALL))
    # A second, larger world in the same database: other members' rows must not count either.
    large = _measure(client, _world(db, make_user, social, LARGE))
    grew = {}
    for path, after in large.items():
        if len(after) > len(small[path]) + SLACK:
            more = Counter(after) - Counter(small[path])
            grew[path] = (len(small[path]), len(after), more.most_common(3))
    assert not grew, "\n".join(f"{p}: {a} -> {b} statements, most repeated: {m}" for p, (a, b, m) in grew.items())
    assert {p: len(s) for p, s in large.items() if len(s) > CEILING} == {}

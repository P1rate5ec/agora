"""Postgres races for community bans (review M3): the same writer banned from two posts at the same moment (one
anonymous) must answer 201-shaped twice (a unique-constraint 500 next to a 201 told the admin both posts share a
writer), and an unban racing a new ban of the same person must never leave a live handle without a ban. Real threads,
separate sessions, a barrier to start them together, setup committed first."""
from __future__ import annotations

import os
import threading

import pytest
from sqlalchemy import select

from agora.core import db as core_db
from agora.modules.questions import community_bans
from agora.modules.questions.models import (
    Question,
    QuestionCommunity,
    QuestionCommunityBan,
    QuestionCommunityBanHandle,
    QuestionCommunityRole,
    QuestionPost,
)

pytestmark = pytest.mark.skipif(not os.environ.get("AGORA_TEST_DATABASE_URL", "").startswith("postgresql"),
                                reason="needs Postgres")
SLUG = "kelp-race"


def _race(works: list) -> list:
    barrier, out, lock = threading.Barrier(len(works)), [], threading.Lock()

    def run(work) -> None:
        s = core_db.session_factory()()
        try:
            barrier.wait()
            res = work(s)
            s.commit()
        except Exception as exc:  # noqa: BLE001 - collected and asserted on
            s.rollback()
            res = exc
        finally:
            s.close()
        with lock:
            out.append(res)

    threads = [threading.Thread(target=run, args=(w,)) for w in works]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return out


def _setup(db, make_user):
    owner, coadmin = make_user("Owner"), make_user("CoAdmin")
    writer, asker = make_user("Writer"), make_user("Asker")
    db.add(QuestionCommunity(slug=SLUG, name="Kelp race", status="approved", created_by=owner.id))
    db.add(QuestionCommunityRole(slug=SLUG, user_id=owner.id, role="owner"))
    db.add(QuestionCommunityRole(slug=SLUG, user_id=coadmin.id, role="admin"))
    q = Question(author_id=asker.id, title="Which kelp strain survives warm tanks?", community=SLUG)
    db.add(q)
    db.flush()
    posts = [QuestionPost(question_id=q.id, author_id=writer.id, kind="answer", body=f"answer {i}", anonymous=i == 0)
             for i in range(4)]
    db.add_all(posts)
    db.commit()
    return (owner, coadmin), writer, [p.id for p in posts]


def test_banning_the_same_writer_from_two_posts_at_once_answers_twice(db, make_user):
    admins, writer, pids = _setup(db, make_user)  # two different admins: each has their own rate-limit lock
    out = _race([lambda s, a=a, p=p: community_bans.ban(s, a.id, SLUG, "post", p, "spam")
                 for a, p in zip(admins, pids[:2], strict=True)])
    assert all(isinstance(o, dict) and o.get("ban_id") for o in out), out
    db.expire_all()
    assert len(db.scalars(select(QuestionCommunityBan).where(QuestionCommunityBan.user_id == writer.id)).all()) == 1
    assert len(db.scalars(select(QuestionCommunityBanHandle).where(
        QuestionCommunityBanHandle.user_id == writer.id)).all()) == 2


def test_unban_racing_a_new_ban_never_leaves_a_live_handle_without_a_ban(db, make_user):
    (owner, coadmin), writer, pids = _setup(db, make_user)
    for _ in range(5):
        s = core_db.session_factory()()
        first = community_bans.ban(s, owner.id, SLUG, "post", pids[2], "spam")["ban_id"]
        s.commit()
        s.close()
        out = _race([lambda s, h=first: community_bans.unban(s, owner.id, SLUG, h),
                     lambda s: community_bans.ban(s, coadmin.id, SLUG, "post", pids[3], "spam")])
        assert not [o for o in out if isinstance(o, Exception)], out
        db.expire_all()
        live = db.scalars(select(QuestionCommunityBanHandle).where(QuestionCommunityBanHandle.user_id == writer.id,
                                                                   QuestionCommunityBanHandle.inert.is_(False))).all()
        bans = db.scalars(select(QuestionCommunityBan).where(QuestionCommunityBan.user_id == writer.id)).all()
        assert len(live) == 1 and len(bans) == 1
        # clean up for the next round
        s = core_db.session_factory()()
        community_bans.unban(s, owner.id, SLUG, live[0].id)
        s.commit()
        s.close()

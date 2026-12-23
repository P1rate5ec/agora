"""The admission check under real races on Postgres (groups/admission.py): the last free seat goes to one person
whatever way they come in, two starts of an interview open one, and two opposite decisions leave one answer."""
from __future__ import annotations

import os

import pytest
from sqlalchemy import func, select

from agora.core import groups as core
from agora.core.db import session_factory
from agora.core.models import Group, GroupMember, User
from agora.modules.groups import service
from agora.modules.groups.models import GroupJoinRequest
from agora.modules.requests import service as requests
from agora.modules.requests.models import Interview
from tests.pg.test_groupsearch_concurrency import _run

pytestmark = pytest.mark.skipif(not os.environ.get("AGORA_TEST_DATABASE_URL", "").startswith("postgresql"),
                                reason="needs Postgres")


def _world(n_new: int, cap: int) -> tuple[str, str, list[str]]:
    with session_factory()() as s:
        admin = User(display_name="admin", adult_confirmed=True, zulip_user_id="za")
        new = [User(display_name=f"n{i}", adult_confirmed=True, zulip_user_id=f"zn{i}") for i in range(n_new)]
        s.add_all([admin, *new])
        s.flush()
        g = core.create_group(s, "race", admin.id, meta={"max_members": cap})
        for u in new:
            service.request_join(s, g.id, u.id)
        s.commit()
        return g.id, admin.id, [u.id for u in new]


def test_the_last_seat_is_given_once_between_an_interview_and_a_request(chat):
    gid, admin, (a, b) = _world(2, cap=2)
    with session_factory()() as s:
        iv = requests.start_group_interview(s, gid, a, admin).id
        req = s.scalar(select(GroupJoinRequest.id).where(GroupJoinRequest.user_id == b))
        s.commit()
    out = _run(2, lambda db, i: requests.decide_group_interview(db, iv, admin, True) if i == 0
               else service.decide_join(db, gid, req, admin, True))
    assert sorted(getattr(o, "status_code", 200) for o in out) == [200, 409], out
    with session_factory()() as s:
        assert s.scalar(select(func.count()).select_from(GroupMember).where(
            GroupMember.group_id == gid, GroupMember.left_at.is_(None))) == 2


def test_starting_an_interview_from_several_tabs_opens_one(chat):
    gid, admin, (a,) = _world(1, cap=5)
    out = _run(6, lambda db, i: requests.start_group_interview(db, gid, a, admin).id)
    assert len(set(out)) == 1 and isinstance(out[0], str), out
    with session_factory()() as s:
        assert s.scalar(select(func.count()).select_from(Interview)) == 1
        assert s.scalar(select(func.count()).select_from(Group).where(Group.kind == "interview")) == 1


def test_a_yes_and_a_no_at_once_leave_one_answer(chat):
    gid, admin, (a,) = _world(1, cap=5)
    with session_factory()() as s:
        iv = requests.start_group_interview(s, gid, a, admin).id
        req = s.scalar(select(GroupJoinRequest.id).where(GroupJoinRequest.user_id == a))
        s.commit()
    out = _run(2, lambda db, i: requests.decide_group_interview(db, iv, admin, i == 0))
    assert sorted(getattr(o, "status_code", 200) for o in out) == [200, 409], out
    with session_factory()() as s:
        admitted = s.get(Interview, iv).decision == "admitted"
        assert s.get(GroupJoinRequest, req).status == ("approved" if admitted else "declined")
        assert core.is_member(s, gid, a) is admitted

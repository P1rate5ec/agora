"""Every way into a group, against every rule: archived, ban, removal, reachability, blocks, a free seat.

Each path is set up while everything is fine; then one thing changes; then the last step runs. Whatever the path, the
person must not end up in the group. The scan at the end fails when a module adds members around the one door
(groups/admission.py)."""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from agora.core import groups as core
from agora.core.models import Group
from agora.modules.groups import api as gapi
from agora.modules.groups import links, service, states
from agora.modules.groups.models import GroupInvite, GroupJoinRequest

ROOT = Path(__file__).resolve().parents[2] / "agora"


class World:
    def __init__(self, db, make_user, social):
        self.db, self.social = db, social
        self.admin, self.mate, self.new = make_user("Admin"), make_user("Mate"), make_user("New")
        self.g: Group = core.create_group(db, "Lab", self.admin.id, [self.mate.id], meta={"max_members": 12})
        db.commit()


# ---- the paths: each prepares and returns the last step -----------------------------------------------------------
def join_request(w):
    req = service.request_join(w.db, w.g.id, w.new.id)
    return lambda: service.decide_join(w.db, w.g.id, req.id, w.admin.id, True)


def group_interview(w):
    from agora.modules.requests import service as requests

    service.request_join(w.db, w.g.id, w.new.id)
    iv = requests.start_group_interview(w.db, w.g.id, w.new.id, w.admin.id)
    return lambda: requests.decide_group_interview(w.db, iv.id, w.admin.id, True)


def direct_invite(w):
    inv = gapi.offer_invite(w.db, w.g.id, w.new.id, w.admin.id)
    return lambda: service.accept_invite(w.db, inv, w.new.id)


def invite_link(w):
    token = links.token_for(links.create_link(w.db, w.g, w.admin.id, max_uses=5))
    return lambda: links.accept(w.db, token, w.new.id)


def group_vote(w):
    from agora.modules.governance import service as gov

    service.request_join(w.db, w.g.id, w.new.id)
    p = {"group_id": w.g.id, "proposer_id": w.mate.id, "payload": {"user_id": w.new.id}}
    return lambda: gov._h_admit_member(w.db, p)


def missing_piece_helper(w):
    from agora.modules.missingpiece import service as mp
    from agora.modules.missingpiece.models import MPPing, MPRequest

    req = MPRequest(author_id=w.admin.id, title="Need a statistician")
    w.db.add(req)
    w.db.flush()
    w.db.add(MPPing(request_id=req.id, user_id=w.new.id, status="helping"))

    def invited_and_accepts():  # an offer to help is no yes to a group: the helper accepts like anyone else
        mp.invite_to_group(w.db, req.id, w.admin.id, w.new.id, w.g.id)
        inv = w.db.scalars(select(GroupInvite).where(GroupInvite.group_id == w.g.id, GroupInvite.user_id == w.new.id)).one()
        service.accept_invite(w.db, inv.id, w.new.id)

    return invited_and_accepts


def team_invite(w):
    from agora.modules.missingpiece import opportunity
    from agora.modules.missingpiece.models import TeamInvite

    inv = TeamInvite(opportunity_id="o", group_id=w.g.id, inviter_id=w.admin.id, user_id=w.new.id)
    w.db.add(inv)
    w.db.flush()
    return lambda: opportunity.answer_invite(w.db, inv.id, w.new.id, True)


def coop_council(w):
    from agora.modules.coopmodel import service as coop
    from agora.modules.coopmodel.models import CMCoop, CMMember

    c = CMCoop(name="Pool", council_group_id=w.g.id, created_by=w.admin.id, rulebook={})
    w.db.add(c)
    w.db.flush()
    m = CMMember(coop_id=c.id, group_id="their-lab", rep_user_id=w.new.id)
    w.db.add(m)
    w.db.flush()
    p = {"id": "v", "group_id": w.g.id, "proposer_id": w.mate.id, "payload": {"coop_id": c.id, "member_id": m.id}}
    return lambda: coop.h_admit_member(w.db, p)


def _paper_room(w):
    from agora.modules.paperrooms.models import PaperRoom
    from agora.modules.requests.models import Connection

    a, b = sorted((w.admin.id, w.new.id))
    room = PaperRoom(group_id=w.g.id, created_by=w.admin.id, key="arxiv:1", arxiv_id="1")
    w.db.add_all([room, Connection(user_a=a, user_b=b)])
    w.db.flush()
    return room


def paper_room_join(w):
    from agora.modules.paperrooms import service as rooms

    room = _paper_room(w)
    return lambda: rooms.join_room(w.db, room.id, w.new.id)


def paper_room_found(w):
    from agora.modules.paperrooms import service as rooms

    _paper_room(w)
    return lambda: rooms._find_existing(w.db, [("arxiv_id", "1")], w.new.id, "network")


def post_discussion(w):
    from agora.modules.feed import service as feed
    from agora.modules.feed.models import FeedDiscussion

    sid = w.social.post_status(w.admin.mastodon_account_id, "a claim")
    w.db.add(FeedDiscussion(status_id=sid, group_id=w.g.id, created_by=w.admin.id))
    w.db.flush()
    return lambda: feed.discuss(w.db, w.new, sid)


PATHS = [join_request, group_interview, direct_invite, invite_link, group_vote, missing_piece_helper, team_invite,
         coop_council, paper_room_join, paper_room_found, post_discussion]
# nobody with a say over the group acts in these: a removal stands (a vote or council proposed by a plain member too)
NO_ADMIN = {"invite_link", "group_vote", "coop_council", "paper_room_join", "paper_room_found", "post_discussion"}


# ---- the rules ----------------------------------------------------------------------------------------------------
def archived(w):
    w.g.status = "archived"


def banned_from_group(w):
    states._upsert(w.db, w.g.id, w.new.id, state="banned", acted_by=w.admin.id)


def suspended_account(w):
    w.new.status = "banned"


def age_check_missing(w):
    w.new.adult_confirmed = w.new.age_checked = False


def blocked_by_a_plain_member(w):
    from agora.modules.moderation.models import Block

    w.db.add(Block(blocker_id=w.mate.id, blocked_id=w.new.id))


def full(w):
    w.g.meta = {**w.g.meta, "max_members": 2}


RULES = [archived, banned_from_group, suspended_account, age_check_missing, blocked_by_a_plain_member, full]


@pytest.fixture
def world(db, make_user, social):
    return World(db, make_user, social)


def _is_in(w) -> bool:
    return core.is_member(w.db, w.g.id, w.new.id)


@pytest.mark.parametrize("path", PATHS, ids=lambda f: f.__name__)
def test_every_path_works_when_nothing_is_wrong(world, path):
    path(world)()
    assert _is_in(world)
    rec = states.get_record(world.db, world.g.id, world.new.id)
    assert rec is not None and rec.state == "member" and rec.via != "unknown"
    assert not gapi.has_pending_join_request(world.db, world.g.id, world.new.id)  # nothing stays open behind them


@pytest.mark.parametrize("rule", RULES, ids=lambda f: f.__name__)
@pytest.mark.parametrize("path", PATHS, ids=lambda f: f.__name__)
def test_no_path_skips_a_rule(world, path, rule):
    last_step = path(world)
    rule(world)
    world.db.flush()
    try:
        last_step()
    except HTTPException as exc:
        assert exc.status_code in (403, 404, 409)
    else:
        assert path is paper_room_found  # it answers "no such room for you" (None) instead of raising
    assert not _is_in(world)


@pytest.mark.parametrize("path", PATHS, ids=lambda f: f.__name__)
def test_a_removal_is_lifted_only_by_an_admin(world, path):
    last_step = path(world)
    states._upsert(world.db, world.g.id, world.new.id, state="removed", acted_by=world.admin.id)
    try:
        last_step()
    except HTTPException as exc:
        assert exc.status_code in (403, 404)
    assert _is_in(world) is (path.__name__ not in NO_ADMIN)


def test_a_vote_about_someone_who_never_asked_sends_an_invite(world, db):
    from agora.modules.governance import service as gov

    p = {"group_id": world.g.id, "proposer_id": world.mate.id, "payload": {"user_id": world.new.id}}
    assert gov._h_admit_member(db, p) == {"invited": world.new.id}
    assert not _is_in(world)
    inv = db.query(GroupInvite).filter_by(group_id=world.g.id, user_id=world.new.id).one()
    service.accept_invite(db, inv.id, world.new.id)
    assert _is_in(world)


def test_the_group_assistant_needs_an_open_group_and_a_free_seat(world, db):
    from agora.modules.agents.assistant import set_assistant

    world.g.ai_policy = "read"
    full(world)
    with pytest.raises(HTTPException) as e:
        set_assistant(db, world.g.id, world.admin.id, True)
    assert e.value.status_code == 409
    world.g.meta = {"max_members": 3}
    assert set_assistant(db, world.g.id, world.admin.id, True)["enabled"]
    set_assistant(db, world.g.id, world.admin.id, False)
    archived(world)
    with pytest.raises(HTTPException) as e:
        set_assistant(db, world.g.id, world.admin.id, True)
    assert e.value.status_code == 409


def test_a_data_conversation_is_not_opened_with_someone_who_blocked_the_member(world, db):
    from agora.modules.datafinder import service as df
    from agora.modules.datafinder.models import DataRequest
    from agora.modules.moderation.models import Block

    r = DataRequest(hit_id="h", searcher_id=world.new.id, card_id="c", group_id=world.g.id, message="hi")
    db.add_all([r, Block(blocker_id=world.new.id, blocked_id=world.admin.id)])
    db.commit()
    df.decide(db, r.id, world.admin.id, True)  # no refusal that would hint at a block: the request just closes
    db.commit()
    row = db.get(DataRequest, r.id)
    assert row.status == "closed" and row.conversation_group_id is None


def test_an_old_invite_does_not_bring_back_someone_removed_later(world, db):
    inv = gapi.offer_invite(db, world.g.id, world.new.id, world.admin.id)
    req = service.request_join(db, world.g.id, world.new.id)
    service.decide_join(db, world.g.id, req.id, world.admin.id, True)
    service.remove(db, world.g, world.admin.id, world.new.id)
    with pytest.raises(HTTPException):
        service.accept_invite(db, inv, world.new.id)
    assert not _is_in(world)


def test_accepting_an_invite_answers_the_open_join_request(world, db):
    req = service.request_join(db, world.g.id, world.new.id)
    inv = gapi.offer_invite(db, world.g.id, world.new.id, world.admin.id)
    service.accept_invite(db, inv, world.new.id)
    assert db.get(GroupJoinRequest, req.id).status == "approved"


def test_only_the_one_door_adds_members():
    """`core.add_member` and `GroupMember(...)` rows are used by core and groups/admission.py alone. A new caller must
    go through `groups.api.admit`."""
    allowed = {"core/groups.py", "core/models.py", "modules/groups/admission.py"}
    call = re.compile(r"\badd_member\(|import[^\n]*\badd_member\b|\bGroupMember\([^)]")
    found = {str(p.relative_to(ROOT)) for p in ROOT.rglob("*.py") if call.search(p.read_text())}
    assert found <= allowed, sorted(found - allowed)

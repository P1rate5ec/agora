"""Launch guarantee C: one may-A-reach-B rule.

The rule lives in moderation (api.may_reach / api.is_reachable): no block in either direction, the rule for younger
members, and the other account is one that may be reached at all (active, age check passed; not banned, deactivated,
held, deleted or never checked). This file walks every launch feature where one member's action reaches or surfaces
another member and checks each against each state of the other account. A feature that reaches the other anyway, or
shows them, is a gap.

Setup runs while the target is an ordinary member; the state is applied afterwards (a block, a ban, a deactivation,
an age hold, ...), as it happens in real life."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import pytest
from sqlalchemy import select

from agora.core import groups as core
from tests.conftest import auth

NAME = "Zephyrine Quillfeather"


@dataclass
class Ctx:
    client: object
    db: object
    social: object
    viewer: object
    target: object
    data: dict


# ---- states of the target ----------------------------------------------------------------------------------------
def _block_by_target(c: Ctx) -> None:
    assert c.client.post(f"/v1/moderation/blocks/{c.viewer.id}", headers=auth(c.target)).status_code == 201


def _block_by_viewer(c: Ctx) -> None:
    assert c.client.post(f"/v1/moderation/blocks/{c.target.id}", headers=auth(c.viewer)).status_code == 201


def _status(value: str) -> Callable[[Ctx], None]:
    def apply(c: Ctx) -> None:
        c.target.status = value
        c.db.commit()
    return apply


def _held(c: Ctx) -> None:
    """A 13-17 account under the 18+ minimum, as account.apply_age_holds leaves it."""
    from agora.modules.account import agehold

    c.target.adult_confirmed = False
    c.target.age_checked = True
    c.db.flush()
    assert agehold.hold(c.db, c.target)
    c.db.commit()


def _younger(c: Ctx) -> None:
    """A 13-17 account under the 18+ minimum that the hold job has not reached yet (default AGORA_MIN_AGE)."""
    c.target.adult_confirmed = False
    c.target.age_checked = True
    c.db.commit()


def _unchecked(c: Ctx) -> None:
    """An account that signed in but never passed the age check (status stays "active")."""
    c.target.adult_confirmed = False
    c.target.age_checked = False
    c.db.commit()


STATES = {
    "blocked_by_target": _block_by_target,
    "blocked_by_viewer": _block_by_viewer,
    "banned": _status("banned"),
    "deactivated": _status("deactivated"),
    "deleted": _status("deleted"),
    "held": _held,
    "younger_not_yet_held": _younger,
    "unchecked": _unchecked,
}
BLOCKS = ("blocked_by_target", "blocked_by_viewer")


# ---- features ----------------------------------------------------------------------------------------------------
def _ok(r) -> bool:
    return 200 <= r.status_code < 300


def _profile(c: Ctx) -> None:
    from agora.modules.profile.models import Profile

    c.db.add(Profile(user_id=c.target.id, display_name=NAME, bio="kelp bleaching in cold-water tanks",
                     fields=["marine biology"], topics=["kelp aquaculture"]))
    c.db.add(Profile(user_id=c.viewer.id, display_name="Viewer", bio="kelp bleaching in cold-water tanks",
                     fields=["marine biology"], topics=["kelp aquaculture"]))
    c.db.commit()


def connect_request(c: Ctx, prepare: bool) -> bool:
    if prepare:
        return False
    return _ok(c.client.post("/v1/requests", json={"to_user_id": c.target.id, "note": "hi"}, headers=auth(c.viewer)))


def group_invite(c: Ctx, prepare: bool) -> bool:
    if prepare:
        c.data["g"] = core.create_group(c.db, "Viewer's lab", c.viewer.id, []).id
        c.db.commit()
        return False
    return _ok(c.client.post(f"/v1/groups/{c.data['g']}/invites", json={"user_id": c.target.id},
                             headers=auth(c.viewer)))


def group_add_by_join_request(c: Ctx, prepare: bool) -> bool:
    """The target asked to join the viewer's group before the state changed; the viewer approves now."""
    if prepare:
        g = core.create_group(c.db, "Open lab", c.viewer.id, [])
        c.db.commit()
        r = c.client.post(f"/v1/groups/{g.id}/join-requests", json={"note": "please"}, headers=auth(c.target))
        assert _ok(r), r.text
        c.data["g"], c.data["jr"] = g.id, r.json()["id"]
        return False
    r = c.client.post(f"/v1/groups/{c.data['g']}/join-requests/{c.data['jr']}/approve", headers=auth(c.viewer))
    return _ok(r) or core.is_member(c.db, c.data["g"], c.target.id)


def accept_request(c: Ctx, prepare: bool) -> bool:
    """The target sent a connect request before the state changed; the viewer accepts now (opens a DM)."""
    if prepare:
        r = c.client.post("/v1/requests", json={"to_user_id": c.viewer.id, "note": "hi"}, headers=auth(c.target))
        assert _ok(r), r.text
        c.data["rid"] = r.json()["id"]
        return False
    return _ok(c.client.post(f"/v1/requests/{c.data['rid']}/accept", json={}, headers=auth(c.viewer)))


def feed_follow(c: Ctx, prepare: bool) -> bool:
    if prepare:
        return False
    return _ok(c.client.post(f"/v1/feed/follow/{c.target.id}", headers=auth(c.viewer)))


def feed_reply(c: Ctx, prepare: bool) -> bool:
    if prepare:
        r = c.client.post("/v1/feed/posts", json={"text": "kelp question", "visibility": "public"},
                          headers=auth(c.target))
        assert r.status_code == 201, r.text
        c.data["sid"] = r.json()["status_id"]
        return False
    return _ok(c.client.post(f"/v1/feed/posts/{c.data['sid']}/replies", json={"text": "an answer"},
                             headers=auth(c.viewer)))


def feed_like(c: Ctx, prepare: bool) -> bool:
    if prepare:
        return feed_reply(c, True)
    return _ok(c.client.post(f"/v1/feed/posts/{c.data['sid']}/like", headers=auth(c.viewer)))


def feed_mention(c: Ctx, prepare: bool) -> bool:
    if prepare:
        accounts = {"zephyrine": c.target.mastodon_account_id}
        c.social.find_accounts = lambda email=None, username=None: (
            [{"id": accounts[username.lower()]}] if username and username.lower() in accounts else [])
        return False
    r = c.client.post("/v1/feed/posts", json={"text": "cc @zephyrine"}, headers=auth(c.viewer))
    assert r.status_code == 201, r.text
    return "@zephyrine" in c.social.called("post_status")[-1][0][1]


def question_answer(c: Ctx, prepare: bool) -> bool:
    if prepare:
        r = c.client.post("/v1/questions", json={"title": "How do you stop kelp from bleaching in tanks?",
                                                 "body": "Our cultures bleach after a week at 18C."},
                          headers=auth(c.target))
        assert r.status_code == 201, r.text
        c.data["qid"] = r.json()["id"]
        return False
    r = c.client.post(f"/v1/questions/{c.data['qid']}/posts", json={"body": "Drop the light to 40 umol and add iodine."},
                      headers=auth(c.viewer))
    return _ok(r)


def question_shown(c: Ctx, prepare: bool) -> bool:
    """The target's own (named) question: shown to others only while they may be reached. Blocks hide it too."""
    if prepare:
        return question_answer(c, True)
    r = c.client.get(f"/v1/questions/{c.data['qid']}", headers=auth(c.viewer))
    listed = c.client.get("/v1/questions", headers=auth(c.viewer)).json()["items"]
    return _ok(r) or c.data["qid"] in [q["id"] for q in listed]


def award(c: Ctx, prepare: bool) -> bool:
    if prepare:
        return False
    r = c.client.post("/v1/reputation/awards", json={"kind": "peer", "receiver_id": c.target.id},
                      headers=auth(c.viewer))
    return _ok(r)


def profile_view(c: Ctx, prepare: bool) -> bool:
    if prepare:
        _profile(c)
        return False
    return _ok(c.client.get(f"/v1/profile/{c.target.id}", headers=auth(c.viewer)))


def avatar_view(c: Ctx, prepare: bool) -> bool:
    if prepare:
        return False
    return _ok(c.client.get(f"/v1/avatars/user/{c.target.id}", headers=auth(c.viewer)))


def people_search(c: Ctx, prepare: bool) -> bool:
    if prepare:
        _profile(c)
        return False
    r = c.client.get("/v1/search", params={"q": "Zephyrine", "type": "people"}, headers=auth(c.viewer))
    assert r.status_code == 200, r.text
    return any(i.get("id") == c.target.id for i in r.json()["results"])


def matching_suggestion(c: Ctx, prepare: bool) -> bool:
    from agora.modules.matching import api as matching

    if prepare:
        _profile(c)
        matching.refresh_fingerprint(c.db, c.target.id)
        matching.refresh_fingerprint(c.db, c.viewer.id)
        c.db.commit()
        items = c.client.get("/v1/matching/suggestions", headers=auth(c.viewer)).json()["items"]
        assert c.target.id in [i["user_id"] for i in items], "setup: the target is suggested while ordinary"
        return False
    items = c.client.get("/v1/matching/suggestions", headers=auth(c.viewer)).json()["items"]
    return c.target.id in [i["user_id"] for i in items]


def matching_people_search(c: Ctx, prepare: bool) -> bool:
    from agora.modules.matching import api as matching

    if prepare:
        return matching_suggestion(c, True)
    hits = matching.search_people(c.db, "kelp bleaching", exclude_user_ids={c.viewer.id}, viewer_id=c.viewer.id)
    return c.target.id in [h["user_id"] for h in hits]


def feed_suggestion(c: Ctx, prepare: bool) -> bool:
    if prepare:
        matching_suggestion(c, True)
        people = c.client.get("/v1/feed/suggestions", headers=auth(c.viewer)).json()["people"]
        assert c.target.id in [p.get("user_id") for p in people], "setup: suggested while ordinary"
        return False
    r = c.client.get("/v1/feed/suggestions", headers=auth(c.viewer))
    assert r.status_code == 200, r.text
    return c.target.id in [p.get("user_id") for p in r.json()["people"]]


def _chat_list(c: Ctx) -> str:
    r = c.client.get("/v1/chat/conversations", headers=auth(c.viewer))
    assert r.status_code == 200, r.text
    return r.text


def chat_dm(c: Ctx, prepare: bool) -> bool:
    """An existing direct chat with the target: no row (name, avatar link, preview, unread) once they are unreachable."""
    from agora.core.bridge import get_chat_bridge

    if prepare:
        chat = get_chat_bridge()
        dm = chat.open_dm([c.viewer.zulip_user_id, c.target.zulip_user_id], "hello")
        chat.send_as_user(c.target.zulip_user_id, dm, "kelp tanks at 18C")
        assert NAME in _chat_list(c), "setup: listed while ordinary"
        return False
    text = _chat_list(c)
    return NAME in text or c.target.id in text or "kelp tanks" in text


def chat_group_preview(c: Ctx, prepare: bool) -> bool:
    """The group conversation stays; the target's latest message shows neither their name nor its text."""
    from agora.core.bridge import get_chat_bridge
    from agora.core.sideeffects import drain

    if prepare:
        g = core.create_group(c.db, "Kelp lab", c.viewer.id, [c.target.id])
        drain(c.db)
        c.db.commit()
        get_chat_bridge().send_as_user(c.target.zulip_user_id, g.zulip_channel_id, "kelp tanks at 18C", topic="t")
        assert NAME in _chat_list(c), "setup: shown while ordinary"
        return False
    text = _chat_list(c)
    return NAME in text or "kelp tanks" in text


def group_member_list(c: Ctx, prepare: bool) -> bool:
    if prepare:
        c.data["g"] = core.create_group(c.db, "Kelp lab", c.viewer.id, [c.target.id]).id
        c.db.commit()
        return False
    r = c.client.get(f"/v1/groups/{c.data['g']}/members", headers=auth(c.viewer))
    assert r.status_code == 200, r.text
    return c.target.id in [m["user_id"] for m in r.json()]


def notification_name(c: Ctx, prepare: bool) -> bool:
    """A notification the target caused earlier: no name, actor or id once they are unreachable."""
    if prepare:
        from agora.core.notify import notify

        notify(c.db, c.viewer.id, "connect_request", "New connect request", f"{NAME} would like to connect.",
               {"request_id": "r1", "from_user_id": c.target.id})
        c.db.commit()
        return False
    r = c.client.get("/v1/notifications", headers=auth(c.viewer))
    assert r.status_code == 200, r.text
    return NAME in r.text or c.target.id in r.text


def feed_home_post(c: Ctx, prepare: bool) -> bool:
    """A post by someone the viewer follows: not on the viewer's home feed once the author is unreachable."""
    if prepare:
        c.social.follow(c.viewer.mastodon_account_id, c.target.mastodon_account_id)
        c.data["sid"] = c.social.post_status(c.target.mastodon_account_id, "kelp tanks at 18C")
        return False
    r = c.client.get("/v1/feed/home", headers=auth(c.viewer))
    assert r.status_code == 200, r.text
    return c.data["sid"] in [i.get("id") for i in r.json()["items"]]


def _connect(c: Ctx) -> None:
    from agora.modules.requests.models import Connection

    a, b = sorted((c.viewer.id, c.target.id))
    c.db.add(Connection(user_a=a, user_b=b))
    c.db.commit()


def connection_list(c: Ctx, prepare: bool) -> bool:
    """An existing connection: not in either form of the viewer's connection list once the target is unreachable."""
    if prepare:
        _connect(c)
        ids = c.client.get("/v1/requests/connections", headers=auth(c.viewer)).json()
        assert c.target.id in ids, "setup: listed while ordinary"
        return False
    ids = c.client.get("/v1/requests/connections", headers=auth(c.viewer))
    detail = c.client.get("/v1/requests/connections?detail=true", headers=auth(c.viewer))
    assert ids.status_code == detail.status_code == 200, detail.text
    return c.target.id in ids.json() or c.target.id in detail.text or NAME in detail.text


def request_detail(c: Ctx, prepare: bool) -> bool:
    """A request the target sent before the state changed: the recipient gets the same 404 as a missing request."""
    if prepare:
        accept_request(c, True)
        assert _ok(c.client.get(f"/v1/requests/{c.data['rid']}", headers=auth(c.viewer))), "setup: readable"
        return False
    r = c.client.get(f"/v1/requests/{c.data['rid']}", headers=auth(c.viewer))
    if not _ok(r):
        missing = c.client.get("/v1/requests/no-such-request", headers=auth(c.viewer))
        assert (r.status_code, r.json()) == (missing.status_code, missing.json())
    return _ok(r)


FEATURES: dict[str, Callable[[Ctx, bool], bool]] = {
    "connection_list": connection_list,
    "request_detail": request_detail,
    "chat_dm": chat_dm,
    "chat_group_preview": chat_group_preview,
    "group_member_list": group_member_list,
    "notification_name": notification_name,
    "feed_home_post": feed_home_post,
    "connect_request": connect_request,
    "accept_request": accept_request,
    "group_invite": group_invite,
    "group_join_approve": group_add_by_join_request,
    "feed_follow": feed_follow,
    "feed_reply": feed_reply,
    "feed_like": feed_like,
    "feed_mention": feed_mention,
    "question_answer": question_answer,
    "question_shown": question_shown,
    "award": award,
    "profile_view": profile_view,
    "avatar_view": avatar_view,
    "people_search": people_search,
    "matching_suggestion": matching_suggestion,
    "matching_people_search": matching_people_search,
    "feed_suggestion": feed_suggestion,
}


def _notes_for(db, user_id: str) -> list:
    from agora.modules.notifications.models import NotificationItem

    db.expire_all()
    return list(db.scalars(select(NotificationItem).where(NotificationItem.user_id == user_id)))


@pytest.mark.parametrize("state", sorted(STATES))
@pytest.mark.parametrize("feature", sorted(FEATURES))
def test_reach_matrix(client, db, social, make_user, monkeypatch, feature, state):
    from agora.core import http

    async def always(*_a, **_k):
        return True

    monkeypatch.setattr(http, "allow_async", always)
    viewer = make_user("Viewer", age_checked=True)
    target = make_user(NAME, age_checked=True)
    c = Ctx(client, db, social, viewer, target, {})
    FEATURES[feature](c, True)
    before = len(_notes_for(db, target.id))
    STATES[state](c)
    reached = FEATURES[feature](c, False)
    assert not reached, f"{feature}: a {state} account was reached or shown"
    assert len(_notes_for(db, target.id)) == before, f"{feature}: a {state} account was notified"


def test_one_rule_answers_for_every_state(db, make_user):
    from agora.modules.moderation import api as mod

    viewer = make_user("Viewer", age_checked=True)
    for state, apply in STATES.items():
        target = make_user(NAME, age_checked=True)
        c = Ctx(None, db, None, viewer, target, {})
        if state in BLOCKS:
            from agora.modules.moderation import service

            a, b = (target, viewer) if state == "blocked_by_target" else (viewer, target)
            service.block(db, a.id, b.id)
            db.commit()
        else:
            apply(c)
        assert mod.may_reach(db, viewer.id, target.id) is False, state
        assert mod.may_reach(db, target.id, viewer.id) is False, state
        if state not in BLOCKS:
            assert mod.is_reachable(db, target.id) is False, state
    ordinary = make_user("Ordinary", age_checked=True)
    assert mod.may_reach(db, viewer.id, ordinary.id) and mod.is_reachable(db, ordinary.id)


@pytest.mark.parametrize("state", sorted(set(STATES) - set(BLOCKS)))
def test_no_digest_email_reaches_an_account_that_may_not_be_reached(db, make_user, state):
    from datetime import timedelta

    from agora.core.ids import utcnow
    from agora.modules.notifications import mail, service
    from agora.modules.notifications.models import EmailOutbox, NotificationItem

    viewer = make_user("Viewer", age_checked=True)
    target = make_user(NAME, age_checked=True)
    service.update_prefs(db, target.id, kinds={"*": {"email_digest": True}})
    db.add(NotificationItem(user_id=target.id, kind="questions.answered", title="Answer", body="", data={},
                            created_at=utcnow() - timedelta(hours=1)))
    db.commit()
    STATES[state](Ctx(None, db, None, viewer, target, {}))
    mail.send_digests(db, now=utcnow())
    assert db.query(EmailOutbox).filter(EmailOutbox.user_id == target.id).count() == 0

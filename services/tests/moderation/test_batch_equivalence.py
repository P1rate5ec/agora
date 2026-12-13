"""The batch helpers that lists use give the same answers as the per-member rules they replace."""
from __future__ import annotations

import pytest

from agora.core import groups as core


def _world(db, make_user, monkeypatch, min_age: str):
    from agora.modules.moderation import safety, service

    monkeypatch.setenv("AGORA_MIN_AGE", min_age)
    viewer = make_user("Viewer")
    people = {
        "plain": make_user("Plain"),
        "blocked_me": make_user("Blocked me"),
        "i_blocked": make_user("I blocked"),
        "banned": make_user("Banned", status="banned"),
        "deactivated": make_user("Deactivated", status="deactivated"),
        "unchecked": make_user("Unchecked", adult_confirmed=False, age_checked=False),
        "teen": make_user("Teen", adult_confirmed=False, age_checked=True),
        "teen_in_group": make_user("Teen in group", adult_confirmed=False, age_checked=True),
        "groups_refuse": make_user("Groups only, refuses"),
        "groups_refuse_shared": make_user("Groups only, shares a group"),
        "groups_filter": make_user("Groups only, filters"),
        "nobody_refuse": make_user("Nobody, refuses"),
        "fields_refuse": make_user("Fields, refuses"),
    }
    service.block(db, people["blocked_me"].id, viewer.id)
    service.block(db, viewer.id, people["i_blocked"].id)
    for key, (allow, outside) in {"groups_refuse": ("groups", "refuse"), "groups_refuse_shared": ("groups", "refuse"),
                                  "groups_filter": ("groups", "filter"), "nobody_refuse": ("nobody", "refuse"),
                                  "fields_refuse": ("fields", "refuse")}.items():
        safety.set_contact_prefs(db, people[key].id, allow, outside)
    g = core.create_group(db, "Lab", viewer.id, [people["groups_refuse_shared"].id])
    teen_group = core.create_group(db, "Teen's lab", people["teen_in_group"].id, [])
    core.add_member(db, teen_group.id, viewer.id)
    db.commit()
    assert g.id and teen_group.id
    return viewer, people


@pytest.mark.parametrize("min_age", ["18", "13"])
def test_requestable_ids_is_can_request(db, make_user, monkeypatch, min_age):
    from agora.modules.moderation import api as mod

    viewer, people = _world(db, make_user, monkeypatch, min_age)
    ids = {u.id for u in people.values()}
    one_by_one = {t for t in ids if mod.can_request(db, viewer.id, t)[0]}
    assert mod.requestable_ids(db, viewer.id, ids) == one_by_one
    assert people["plain"].id in one_by_one and people["blocked_me"].id not in one_by_one
    # and from a younger member's side
    teen = people["teen"]
    assert mod.requestable_ids(db, teen.id, ids | {viewer.id}) == {
        t for t in ids | {viewer.id} if t != teen.id and mod.can_request(db, teen.id, t)[0]}


@pytest.mark.parametrize("min_age", ["18", "13"])
def test_minor_ids_is_is_minor(db, make_user, monkeypatch, min_age):
    from agora.modules.account import agehold
    from agora.modules.moderation import api as mod

    viewer, people = _world(db, make_user, monkeypatch, min_age)
    held = make_user("Held", adult_confirmed=False, age_checked=True)
    agehold.hold(db, held)
    db.commit()
    ids = {u.id for u in people.values()} | {viewer.id, held.id}
    assert mod.minor_ids(db, ids) == {u for u in ids if mod.is_minor(db, u)}


def test_visible_cards_is_visible_profile(db, make_user, monkeypatch):
    from agora.modules.profile import api as prof
    from agora.modules.profile.models import Profile
    from agora.modules.requests.models import Connection

    viewer, people = _world(db, make_user, monkeypatch, "18")
    friend = make_user("Friend")
    db.add(Connection(user_a=min(viewer.id, friend.id), user_b=max(viewer.id, friend.id), request_id="r"))
    for i, u in enumerate([*people.values(), friend]):
        db.add(Profile(user_id=u.id, display_name=f"Shown {i}", bio="bio", fields=["kelp"], career_stage="postdoc",
                       visibility={"display_name": ["public", "matches", "private"][i % 3],
                                   "fields": ["public", "matches"][i % 2]}))
    db.commit()
    ids = {u.id for u in people.values()} | {friend.id, viewer.id}
    fields = ("career_stage", "fields")
    cards = prof.visible_cards(db, ids, viewer.id, fields)
    for uid in ids:
        one = prof.visible_profile(db, uid, viewer.id)
        if one is None:
            assert uid not in cards, uid
            continue
        assert cards[uid]["display_name"] == one["display_name"], uid
        for f in fields:
            assert cards[uid].get(f) == one.get(f), (uid, f)


def test_flair_many_is_flair_for(db, make_user, monkeypatch):
    from agora.modules.reputation import awards, flairs, service

    viewer, people = _world(db, make_user, monkeypatch, "13")
    service.set_visibility(db, people["plain"].id, "connections")
    service.credit(db, people["groups_filter"].id, 500, "award.peer", "k1", capped=False)
    db.commit()
    ids = [u.id for u in people.values()] + [viewer.id, "nobody"]
    for who in (viewer.id, people["teen"].id, None):
        assert flairs.flair_many(db, ids, who) == awards.flair_for(db, ids, who), who
    shown = flairs.flair_many(db, ids, viewer.id)
    assert shown[people["groups_filter"].id] and shown[people["plain"].id] is None and shown["nobody"] is None

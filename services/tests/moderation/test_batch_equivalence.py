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


@pytest.mark.parametrize("min_age", ["18", "13"])
def test_may_reach_ids_is_may_reach(db, make_user, monkeypatch, min_age):
    from agora.modules.moderation import api as mod

    viewer, people = _world(db, make_user, monkeypatch, min_age)
    ids = {u.id for u in people.values()} | {viewer.id, "nobody"}
    for who in (viewer, people["teen"], people["banned"]):
        assert mod.may_reach_ids(db, who.id, ids) == {b for b in ids if mod.may_reach(db, who.id, b)}, who.display_name


@pytest.mark.parametrize("min_age", ["18", "13"])
def test_avatars_for_is_avatar_for(db, make_user, monkeypatch, min_age):
    from agora.modules.avatars import api as avatars
    from agora.modules.avatars.models import AvatarsAvatar
    from agora.modules.requests.models import Connection

    viewer, people = _world(db, make_user, monkeypatch, min_age)
    extra = {level: make_user(f"Photo {level}") for level in ("public", "followers", "matches", "private")}
    friends = {level: make_user(f"Friend {level}") for level in ("public", "followers", "matches", "private")}
    removed, builder = make_user("Removed"), make_user("Builder, has a picture")
    for u in friends.values():
        a, b = sorted((viewer.id, u.id))
        db.add(Connection(user_a=a, user_b=b, request_id="r"))
    for u in people.values():
        db.add(AvatarsAvatar(user_id=u.id, mode="photo", photo=b"x", photo_visibility="public", photo_version=3))
    for level, u in [*extra.items(), *friends.items()]:
        db.add(AvatarsAvatar(user_id=u.id, mode="photo", photo=b"x", photo_visibility=level))
    db.add(AvatarsAvatar(user_id=removed.id, mode="photo", photo=b"x", photo_removed=True, photo_visibility="public"))
    db.add(AvatarsAvatar(user_id=builder.id, mode="builder", photo=b"x", photo_visibility="public"))
    db.add(AvatarsAvatar(user_id=viewer.id, mode="photo", photo=b"x", photo_visibility="private"))
    db.commit()
    ids = [u.id for u in (*people.values(), *extra.values(), *friends.values(), removed, builder, viewer)] + ["nobody"]
    for who in (viewer.id, people["teen"].id, None):
        assert avatars.avatars_for(db, ids, who) == {i: avatars.avatar_for(db, i, who) for i in ids}, who
    seen = avatars.avatars_for(db, ids, viewer.id)
    assert seen[extra["public"].id]["mode"] == "photo" and seen[extra["matches"].id]["mode"] == "builder"
    assert seen[friends["matches"].id]["mode"] == "photo" and seen[friends["private"].id]["mode"] == "builder"


def test_membership_states_is_membership_state(db, make_user):
    from agora.modules.groups import api as groups
    from agora.modules.groups.models import GroupInvite, GroupJoinRequest, GroupMemberRecord

    me, owner = make_user("Me"), make_user("Owner")
    made = {k: core.create_group(db, k, owner.id, [me.id] if k.startswith("member") else []).id
            for k in ("member", "member_was_removed", "none", "invited", "declined", "pending", "removed", "banned")}
    db.add(GroupInvite(group_id=made["invited"], user_id=me.id, invited_by=owner.id))
    db.add(GroupInvite(group_id=made["declined"], user_id=me.id, invited_by=owner.id, status="declined"))
    db.add(GroupJoinRequest(group_id=made["pending"], user_id=me.id))
    db.add(GroupMemberRecord(group_id=made["removed"], user_id=me.id, state="removed"))
    db.add(GroupMemberRecord(group_id=made["member_was_removed"], user_id=me.id, state="removed"))
    db.add(GroupMemberRecord(group_id=made["banned"], user_id=me.id, state="banned"))
    db.commit()
    got = groups.membership_states(db, made.values(), me.id)
    assert got == {g: groups.membership_state(db, g, me.id) for g in made.values()}
    assert {k: got[g] for k, g in made.items()} == {
        "member": "member", "member_was_removed": "member", "none": "none", "invited": "invited", "declined": "none",
        "pending": "pending", "removed": "removed", "banned": "banned"}


def test_matching_signals_in_batches(db, make_user):
    from agora.core.ids import utcnow
    from agora.modules.integrations import api as integrations
    from agora.modules.integrations.models import IntegrationConnection
    from agora.modules.matching import api as matching
    from agora.modules.matching import fingerprint
    from agora.modules.profile import api as prof
    from agora.modules.profile.models import Profile
    from agora.modules.profile.service import MATCH_FIELDS

    people = [make_user(f"P{i}", orcid=[None, "https://orcid.org/0000-0002-1825-0097", "0000-0001-5109-3700"][i % 3])
              for i in range(6)]
    for i, u in enumerate(people[:5]):
        db.add(Profile(user_id=u.id, display_name=u.display_name, bio="kelp forests", topics=["kelp"], methods=["qPCR"],
                       visibility=dict.fromkeys(MATCH_FIELDS, "private") if i == 2 else {}))
        db.add(IntegrationConnection(user_id=u.id, source=["openalex", "github"][i % 2], consent_at=utcnow(),
                                     account_id=f"https://openalex.org/A{i}", linked_orcid="0000-0002-1694-233X"))
    db.flush()
    for u in people:
        fingerprint.refresh(db, u.id)
    db.commit()
    ids = [u.id for u in people]
    assert integrations.own_author_keys_many(db, ids) == {i: integrations.own_author_keys(db, i) for i in ids}
    assert matching.similarities(db, ids[0], ids) == {i: matching.similarity(db, ids[0], i) for i in ids}
    assert prof.hidden_from_matching_ids(db, ids) == {i for i in ids if prof.hidden_from_matching(db, i)} == {ids[2]}

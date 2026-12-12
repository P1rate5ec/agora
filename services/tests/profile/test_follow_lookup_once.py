"""A list of profiles asks the feed engine whom the viewer follows once, not once per profile (2026-12-11 server walks:
hundreds of reads on one member's engine token in seconds, then the engine's rate limit)."""
from agora.modules.profile import service
from tests.conftest import auth


def test_followers_fields_read_following_once_per_request(client, make_user, db, social, monkeypatch):
    viewer = make_user("V")
    owners = [make_user(f"O{i}") for i in range(5)]
    for o in owners:
        client.patch("/v1/profile/me", headers=auth(o), json={"bio": f"bio {o.id}", "visibility": {"bio": "followers"}})
    social.follow(viewer.mastodon_account_id, owners[0].mastodon_account_id)
    calls = []
    real = social.following
    monkeypatch.setattr(social, "following", lambda acct: calls.append(acct) or real(acct))
    db.info.pop("profile_viewer_following", None)
    seen = [service.visible(db, o.id, viewer.id) for o in owners]
    assert calls == [viewer.mastodon_account_id]
    assert seen[0]["bio"] == f"bio {owners[0].id}"
    assert all("bio" not in s for s in seen[1:])


def test_no_engine_read_when_no_field_is_for_followers(client, make_user, db, social, monkeypatch):
    viewer, owner = make_user("V"), make_user("O")
    client.patch("/v1/profile/me", headers=auth(owner), json={"bio": "b", "visibility": {"bio": "matches"}})
    calls = []
    monkeypatch.setattr(social, "following", lambda acct: calls.append(acct) or [])
    db.info.pop("profile_viewer_following", None)
    assert "bio" not in service.visible(db, owner.id, viewer.id)
    assert calls == []

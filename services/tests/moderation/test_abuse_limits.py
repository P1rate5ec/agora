"""Names that pose as Agora or as another public group, and the lower limits of a new account."""
from __future__ import annotations

from datetime import timedelta

import pytest

from agora.core.errors import BadRequest
from agora.core.ids import utcnow
from agora.modules.moderation import api, names, newcomers
from tests.conftest import auth


@pytest.mark.parametrize("name", ["Agora", "Agora Support", "AGORA  team", "Аgоrа Support", "Ag0ra Admin", "A g o r a staff", "Official Agora help",
                                  "Moderator", "Support Team", "Agora\u200b Security", "AgoraSupport"])
def test_nobody_poses_as_agora(name):
    assert names.claims_agora(name)
    with pytest.raises(BadRequest):
        api.check_name(name)


@pytest.mark.parametrize("name", ["Agora readers in Berlin", "Agoraphobia support group", "Peer support in chronic pain", "Security research", "Team science",
                                  "TGFβ signalling", "Агорафобия", "Lin Wei", "Ana Support-Vector", "Moderator variables in regression"])
def test_ordinary_names_pass(name):
    assert api.check_name(name) == name


def test_direction_marks_are_dropped_and_an_empty_name_is_refused():
    assert api.check_name("Lab\u202e notes\u200b") == "Lab notes"
    with pytest.raises(BadRequest):
        api.check_name("\u200b\u200b")


def test_two_public_groups_may_not_look_the_same(client, make_user):
    a, b = make_user("A"), make_user("B")

    def group(user, name):
        return client.post("/v1/groups", json={"name": name}, headers=auth(user)).json()["id"]

    def publish(user, gid, **more):
        return client.patch(f"/v1/groups/{gid}", json={"visibility": "public", **more}, headers=auth(user)).status_code

    assert publish(a, group(a, "Bayesian Methods")) == 200
    twin = group(b, "Bауеsiаn methods")  # Cyrillic look-alikes; private is fine, it is only shown to people invited
    assert publish(b, twin) == 409
    assert publish(b, twin, name="Bayes in Berlin") == 200
    assert client.patch(f"/v1/groups/{twin}", json={"name": "BAYESIAN METHODS"}, headers=auth(b)).status_code == 409


def test_groups_and_profiles_may_not_carry_agoras_name(client, make_user):
    u = make_user("U")
    assert client.post("/v1/groups", json={"name": "Agora Support"}, headers=auth(u)).status_code == 400
    assert client.patch("/v1/profile/me", json={"display_name": "Agora Admin"}, headers=auth(u)).status_code == 400
    db_name = client.get("/v1/profile/me", headers=auth(u)).json()
    assert "Agora Admin" not in str(db_name)


def test_a_new_account_has_lower_daily_limits(db, make_user):
    new, old = make_user("New"), make_user("Old")
    old.created_at = utcnow() - timedelta(days=10)
    db.flush()
    cap = newcomers.PER_DAY["feed.post"]
    assert sum(api.allow_action(db, new.id, "feed.post", 60, 3600) for _ in range(cap + 5)) == cap
    assert sum(api.allow_action(db, old.id, "feed.post", 60, 3600) for _ in range(cap + 5)) == cap + 5
    assert sum(api.allow_action(db, new.id, "report", 60, 3600) for _ in range(30)) == 30  # safety tools are never slowed down


def test_the_cap_ends_with_the_first_days_and_can_be_switched_off(db, make_user, monkeypatch):
    u = make_user("U")
    assert api.new_account_cap(db, u.id, "requests.send") == newcomers.PER_DAY["requests.send"]
    monkeypatch.setenv("AGORA_NEW_ACCOUNT_HOURS", "0")
    assert api.new_account_cap(db, u.id, "requests.send") is None


def test_connect_requests_of_a_new_account_stop_early(client, db, make_user):
    new = make_user("New")
    people = [make_user(f"P{i}") for i in range(12)]
    codes = [client.post("/v1/requests", json={"to_user_id": p.id}, headers=auth(new)).status_code for p in people]
    assert codes.count(201) == newcomers.PER_DAY["requests.send"] and codes[-1] == 429


def test_refusals_of_the_filter_read_like_words():
    said = api.plain_reasons(["spam:repeated_links", "wordlist:something", "contact_harvesting"])
    assert "links" in said and "something" not in said and "_" not in said and ":" not in said

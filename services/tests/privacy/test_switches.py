"""Every privacy switch against every surface where one member can turn up for another.

A surface answers one question: is `target` shown to, or asked for, `viewer` here? A new feature that suggests, lists
or contacts people adds one line to SURFACES; the switches are then tested against it."""
from __future__ import annotations

import pytest

from agora.core import release
from agora.modules.account import lifecycle
from agora.modules.matching import api as matching
from agora.modules.moderation import safety
from agora.modules.moderation import service as moderation
from agora.modules.profile.models import Profile
from tests.conftest import auth

TOPIC = "coral reef ecology"
PUBLIC = dict.fromkeys(("bio", "fields", "methods", "topics", "open_questions"), "public")
SHARED = dict.fromkeys(("bio", "fields", "methods", "topics", "open_questions"), True)


@pytest.fixture(autouse=True)
def every_module(monkeypatch):
    monkeypatch.setenv("AGORA_FEATURES_ENABLED", "all")
    release.reload()
    yield
    release.reload()


@pytest.fixture
def pair(db, make_user):
    out = []
    for name in ("Vera Viewer", "Tariq Target"):
        u = make_user(name)
        db.add(Profile(user_id=u.id, display_name=name, bio=f"I study {TOPIC}", fields=["Biology"], methods=["scuba survey"],
                       topics=[TOPIC], visibility=dict(PUBLIC), agent_shareable=dict(SHARED), onboarding={}))
        db.flush()
        matching.refresh_fingerprint(db, u.id)
        out.append(u)
    db.commit()
    return out


# ---- the switches: what `target` (or `viewer`) turned on ---------------------------------------------------------
def target_blocks(db, viewer, target):
    moderation.block(db, target.id, viewer.id)


def viewer_blocks(db, viewer, target):
    moderation.block(db, viewer.id, target.id)


def viewer_mutes(db, viewer, target):
    safety.mute(db, viewer.id, target.id)


def target_mutes(db, viewer, target):
    safety.mute(db, target.id, viewer.id)


def not_in_search(db, viewer, target):
    lifecycle.update_privacy(db, target.id, {"appear_in_search": False})


def all_private(db, viewer, target):
    p = db.query(Profile).filter_by(user_id=target.id).one()
    p.visibility = dict.fromkeys(PUBLIC, "private")
    db.flush()
    matching.refresh_fingerprint(db, target.id)


def deactivated(db, viewer, target):
    lifecycle.deactivate(db, target.id)


# ---- the surfaces ------------------------------------------------------------------------------------------------
def people_search(client, db, viewer, target):
    return target.id in client.get("/v1/search", params={"q": "coral reef", "type": "people"}, headers=auth(viewer)).text


def suggestions(client, db, viewer, target):
    return target.id in client.get("/v1/matching/suggestions", headers=auth(viewer)).text


def missing_piece(client, db, viewer, target):
    from agora.modules.missingpiece.models import MPPing

    r = client.post("/v1/missingpiece/requests", json={"title": "Help with a coral reef survey", "description": TOPIC,
                                                       "skills": ["scuba survey"]}, headers=auth(viewer))
    assert r.status_code == 201, r.text
    return db.query(MPPing).filter_by(user_id=target.id).count() > 0


def ai_suggestions(client, db, viewer, target):
    from agora.modules.agents import personal

    client.put("/v1/agents/settings", json={"ai_opt_in": True}, headers=auth(viewer))
    assert client.post("/v1/agents/personal", json={"name": "Helper"}, headers=auth(viewer)).status_code < 300
    return target.id in str(personal.suggest_people(db, viewer.id))


def own_ai_app(client, db, viewer, target):
    from tests.byoagent.test_byoagent import call, mk

    _agent, token = mk(client, viewer, ["people.search"])
    out = call(client, token["token"], "search_people", {"query": TOPIC})
    assert not out["isError"], out
    return target.id in str(out)


def recruit_labs(client, db, viewer, target):
    """Many Hands and Unfinished Business look for people with words the asker typed."""
    return target.id in str(matching.search_people(db, TOPIC, exclude_user_ids=[viewer.id], viewer_id=viewer.id, basis="public"))


SURFACES = {f.__name__: f for f in (people_search, suggestions, missing_piece, ai_suggestions, own_ai_app, recruit_labs)}
SWITCHES = {f.__name__: f for f in (target_blocks, viewer_blocks, viewer_mutes, target_mutes, not_in_search, all_private, deactivated)}
# Pairs where the switch does not promise anything, with the reason.
NOT_PROMISED = {
    ("viewer_mutes", "people_search"): "a mute hides posts, messages and suggestions; looking someone up still finds them",
    ("viewer_mutes", "own_ai_app"): "the same search, made by the member's own app",
    ("viewer_mutes", "recruit_labs"): "the same search",
    ("target_mutes", "people_search"): "the muted member is not told, so nothing changes for them",
    ("target_mutes", "suggestions"): "the muted member is not told",
    ("target_mutes", "ai_suggestions"): "the muted member is not told",
    ("target_mutes", "own_ai_app"): "the muted member is not told",
    ("target_mutes", "recruit_labs"): "the muted member is not told; each feature checks the mute before it asks",
    ("not_in_search", "suggestions"): "the setting says people search; suggestions follow who may see the profile",
}


@pytest.mark.parametrize("surface", SURFACES)
def test_the_surface_shows_the_member_without_any_switch(client, db, pair, surface):
    assert SURFACES[surface](client, db, *pair), "the switches below would prove nothing"


@pytest.mark.parametrize("surface", SURFACES)
@pytest.mark.parametrize("switch", SWITCHES)
def test_switch_is_honoured(client, db, pair, switch, surface):
    if (switch, surface) in NOT_PROMISED:
        pytest.skip(NOT_PROMISED[(switch, surface)])
    SWITCHES[switch](db, *pair)
    db.commit()
    assert not SURFACES[surface](client, db, *pair)

"""Groups made by a feature that is switched off stay out of every list and are not opened by id; they come back as
they were when the feature is switched on again. Member lists leave out people who may not be shown to the viewer;
the public member count stays the group's size."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from agora.core import groups as core
from agora.core.sideeffects import drain as drain_side_effects
from agora.modules.groups import origin
from tests.conftest import auth

ROOT = Path(__file__).resolve().parents[2] / "agora"


def test_every_group_kind_in_the_code_has_an_owning_module():
    calls = re.compile(r"create_group\((?:[^()]|\([^()]*\))*?kind=\"([a-z_]+)\"", re.DOTALL)
    found = set()
    for path in ROOT.rglob("*.py"):
        found |= set(calls.findall(path.read_text()))
    assert found, "the scan found no group kinds"
    assert found <= set(origin.KIND_MODULE), sorted(found - set(origin.KIND_MODULE))


def _paper_room(db, make_user):
    ann, bo = make_user("Ann"), make_user("Bo")
    g = core.create_group(db, "Paper: kelp photobiology", ann.id, [bo.id], kind="paper_room",
                          meta={"visibility": "public"})
    drain_side_effects(db)
    db.commit()
    return ann, bo, g


def _seen(client, user, g) -> dict[str, bool]:
    h = auth(user)
    return {
        "mine": g.id in [x["id"] for x in client.get("/v1/groups", headers=h).json()],
        "open": client.get(f"/v1/groups/{g.id}", headers=h).status_code == 200,
        "members": client.get(f"/v1/groups/{g.id}/members", headers=h).status_code == 200,
        "explore": g.id in [x["id"] for x in client.get("/v1/groups/explore", params={"q": "kelp"}, headers=h).json()["groups"]],
        "preview": client.get(f"/v1/groups/{g.id}/preview", headers=h).status_code == 200,
        "states": g.id in [x["group_id"] for x in client.get("/v1/groups/memberships/mine", headers=h).json()],
        "search": g.id in [x["id"] for x in client.get("/v1/search", params={"q": "kelp", "type": "groups"},
                                                      headers=h).json()["results"]],
        "chats": g.zulip_channel_id in [c["conversation_id"] for c in
                                        client.get("/v1/chat/conversations", headers=h).json()["conversations"]],
    }


def test_a_switched_off_features_groups_are_hidden_and_come_back(client, db, make_user, monkeypatch):
    from agora.core import http

    async def always(*_a, **_k):
        return True

    monkeypatch.setattr(http, "allow_async", always)
    ann, bo, g = _paper_room(db, make_user)
    cy = make_user("Cy")
    on = _seen(client, bo, g)
    assert all(on.values()), on
    assert _seen(client, cy, g)["explore"]
    monkeypatch.setenv("AGORA_FEATURE_PAPERROOMS", "off")
    for who in (ann, bo):
        off = _seen(client, who, g)
        assert not any(off.values()), off
    assert not _seen(client, cy, g)["explore"]
    monkeypatch.delenv("AGORA_FEATURE_PAPERROOMS")
    assert all(_seen(client, bo, g).values())


def test_a_study_group_is_never_hidden_by_the_registry(monkeypatch, db, make_user):
    ann = make_user("Ann")
    g = core.create_group(db, "Lab", ann.id, [])
    for m in set(origin.KIND_MODULE.values()) - {"groups", "requests", "feed"}:
        monkeypatch.setenv(f"AGORA_FEATURE_{m.upper()}", "off")
    assert origin.shown(g)
    assert origin.off_kinds() == {k for k, m in origin.KIND_MODULE.items() if m not in ("groups", "requests", "feed")}


def _hold(db, user):
    from agora.modules.account import agehold

    user.adult_confirmed, user.age_checked = False, True
    db.flush()
    assert agehold.hold(db, user)


@pytest.mark.parametrize("state", ["banned", "deactivated", "deleted", "held", "blocked_by_them", "blocked_by_me"])
def test_member_list_leaves_out_people_who_may_not_be_shown(client, db, make_user, state):
    from agora.modules.moderation import service as moderation

    ann, bo, cy = make_user("Ann"), make_user("Bo"), make_user("Zephyrine Quillfeather")
    g = core.create_group(db, "Lab", ann.id, [bo.id, cy.id])
    db.commit()
    if state in ("banned", "deactivated", "deleted"):
        cy.status = state
    elif state == "held":
        _hold(db, cy)
    elif state == "blocked_by_them":
        moderation.block(db, cy.id, ann.id)
    else:
        moderation.block(db, ann.id, cy.id)
    db.commit()
    r = client.get(f"/v1/groups/{g.id}/members", headers=auth(ann))
    assert r.status_code == 200
    assert [m["user_id"] for m in r.json()] == [ann.id, bo.id]
    assert "Zephyrine" not in r.text
    # The member count is the group's size (a public product rule), the same whoever asks and whatever their blocks.
    counts = {client.get(f"/v1/groups/{g.id}", headers=auth(u)).json()["member_count"] for u in (ann, bo)}
    assert counts == {3}

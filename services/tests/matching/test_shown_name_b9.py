"""Audit B9 (matching side): cards and the saved list show the name as the viewer may see it (the profile's visible
`display_name`), never `User.display_name` directly; unknown or hidden -> "Member"."""
from __future__ import annotations

from agora.modules.matching import api, service
from tests.matching.fixtures import BIOLOGIST, PHYSICIST


def _pair(db, make_user, world):
    a, b = make_user("Ana"), make_user("Real Name Ben")
    world.profiles[a.id], world.profiles[b.id] = dict(PHYSICIST), dict(BIOLOGIST)
    for u in (a, b):
        api.refresh_fingerprint(db, u.id)
    db.commit()
    return a, b


def test_card_uses_the_visible_name(db, make_user, world):
    a, b = _pair(db, make_user, world)
    world.visible[b.id] = dict(BIOLOGIST, display_name="Dr B")
    assert service.suggestions(db, a.id)[0]["display_name"] == "Dr B"


def test_hidden_name_is_never_read_from_the_account(db, make_user, world):
    a, b = _pair(db, make_user, world)
    world.visible[b.id] = dict(BIOLOGIST)  # the viewer may not see Ben's name
    assert service.suggestions(db, a.id)[0]["display_name"] == "Member"
    service.save(db, a.id, b.id)
    db.commit()
    assert [i["display_name"] for i in service.saved_list(db, a.id)] == ["Member"]

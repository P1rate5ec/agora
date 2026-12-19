"""A mediator whose conflicts cannot be checked is never assigned (fail closed)."""
from agora.modules.governance import disputes
from agora.modules.moderation import api as mod_api
from agora.modules.requests import api as req_api


def test_unrelated_mediator_is_free_and_connected_or_blocked_is_conflicted(db, make_user, monkeypatch):
    med, party = make_user(), make_user()
    assert disputes._conflicted(db, med.id, [party.id]) is False
    assert disputes._conflicted(db, med.id, [med.id]) is True
    with monkeypatch.context() as m:
        m.setattr(req_api, "are_connected", lambda db, a, b: True)
        assert disputes._conflicted(db, med.id, [party.id]) is True
    with monkeypatch.context() as m:
        m.setattr(mod_api, "is_blocked", lambda db, a, b: True)
        assert disputes._conflicted(db, med.id, [party.id]) is True


def test_a_check_that_fails_counts_as_a_conflict(db, make_user, monkeypatch):
    med, party = make_user(), make_user()

    def broken(*a, **kw):
        raise RuntimeError("down")

    with monkeypatch.context() as m:
        m.setattr(req_api, "are_connected", broken)
        assert disputes._conflicted(db, med.id, [party.id]) is True
    with monkeypatch.context() as m:
        m.setattr(mod_api, "is_blocked", broken)
        assert disputes._conflicted(db, med.id, [party.id]) is True

"""deps degrade gracefully when another module is missing, and work against whatever real modules exist."""
from agora.modules.matching import deps, service


def test_missing_modules_give_safe_fallbacks(db, monkeypatch):
    monkeypatch.setattr(deps, "_api", lambda name: None)
    assert deps.get_profile(db, "x") is None
    assert deps.profile_text(db, "x") == ""
    assert deps.visible_profile(db, "x", "y") is None
    assert deps.works_for(db, "x") == []
    assert deps.blocked_ids(db, "x") == set()
    assert deps.is_blocked(db, "x", "y") is False
    assert deps.connected_or_pending(db, "x") == set()
    assert deps.has_pending(db, "x", "y") is False
    assert deps.are_connected(db, "x", "y") is False


def test_real_modules_smoke(db, make_user):
    a, b = make_user("A"), make_user("B")
    # no profiles or works yet: cold start returns nothing and never raises
    assert service.suggestions(db, a.id) == []
    assert service.search_people(db, "microscopy", exclude_user_ids=[b.id]) == []


def test_has_pending_is_both_directions_in_one_query(db, make_user):
    from sqlalchemy import event

    from agora.modules.requests.models import ConnectRequest, pair_key

    a, b, c = make_user("A"), make_user("B"), make_user("C")
    db.add(ConnectRequest(from_user_id=a.id, to_user_id=b.id, status="pending", pair_key=pair_key(a.id, b.id)))
    db.flush()
    seen: list[str] = []

    def count(_conn, _cursor, statement, *_args):
        seen.append(statement)

    engine = db.get_bind()
    event.listen(engine, "before_cursor_execute", count)
    try:
        # The usual case in a suggestions call: no request. One query, not one per direction.
        assert deps.has_pending(db, a.id, c.id) is False
        assert len(seen) == 1
        assert deps.has_pending(db, a.id, b.id) is True
        assert deps.has_pending(db, b.id, a.id) is True
    finally:
        event.remove(engine, "before_cursor_execute", count)

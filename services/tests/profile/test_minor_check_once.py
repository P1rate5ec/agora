"""One profile view asks "is the owner a younger member?" at most once, not once per field (load test 2026-12-16:
GET /v1/profile/me ran ~50 queries, 48 of them the same user lookup). Visibility results are unchanged."""
from agora.modules.profile import api, service
from agora.modules.profile.schemas import ProfileIn


def _count_minor_checks(monkeypatch) -> list[str]:
    calls: list[str] = []
    real = service._is_minor

    def counting(db, user_id):
        calls.append(user_id)
        return real(db, user_id)

    monkeypatch.setattr(service, "_is_minor", counting)
    return calls


def test_full_view_and_visible_profile_check_minor_once(db, make_user, monkeypatch):
    a = make_user("Ann", age_checked=True, adult_confirmed=True)
    viewer = make_user("V", age_checked=True, adult_confirmed=True)
    service.apply(db, a.id, ProfileIn(display_name="Ann", bio="Plankton", fields=["Physics"], languages=["en"]))
    row = service.get_row(db, a.id)
    expected = {f: service.level_of(row, f) for f in service.CONTENT_FIELDS}

    calls = _count_minor_checks(monkeypatch)
    view = service.full_view(row)
    assert view["visibility"] == expected
    assert view["agent_shareable"] == {f: expected[f] == "public" for f in service.CONTENT_FIELDS}
    assert len(calls) == 1

    calls.clear()
    seen = api.visible_profile(db, a.id, viewer.id)
    assert seen is not None and seen["languages"] == ["en"]
    assert len(calls) <= 2  # the signed-out guard may ask once more; never once per field

    calls.clear()
    assert service.hidden_from_matching(db, a.id) is False
    assert service.matching_view(db, a.id) is not None
    assert len(calls) == 2  # one per call


def test_saved_levels_still_win_over_defaults(db, make_user):
    a = make_user("Ann", age_checked=True, adult_confirmed=True)
    service.apply(db, a.id, ProfileIn(display_name="Ann", bio="Plankton", visibility={"bio": "private"}))
    row = service.get_row(db, a.id)
    levels = service.levels_of(row)
    assert levels["bio"] == "private"
    assert levels == {f: service.level_of(row, f) for f in service.CONTENT_FIELDS}
    assert "bio" not in (api.visible_profile(db, a.id, make_user("V").id) or {})

"""A suggestions call loads the viewer's user row once, not once per candidate (load test 2026-12-16: ~80 of ~190
queries per call were the viewer again, because the session's identity map holds rows only weakly)."""
from sqlalchemy import event

from agora.core.db import session_factory
from agora.modules.matching import api, service
from agora.modules.profile import service as profile
from agora.modules.profile.schemas import ProfileIn


def test_suggestions_load_the_viewer_once(db, make_user):
    ids = []
    for i in range(7):
        u = make_user(f"M{i}", age_checked=True, adult_confirmed=True)
        profile.apply(db, u.id, ProfileIn(display_name=f"M{i}", bio="Plankton blooms and diffusion models",
                                          fields=["Ecology"], methods=["Bayesian inference"], topics=["Plankton"]))
        api.refresh_fingerprint(db, u.id)
        ids.append(u.id)
    db.commit()
    viewer = ids[0]

    with session_factory()() as s:  # a fresh session: nothing of the viewer is cached yet
        seen: list[tuple[str, object]] = []

        def log(_conn, _cursor, statement, parameters, *_a):
            if "FROM users" in statement:
                seen.append((statement, parameters))

        engine = s.get_bind()
        event.listen(engine, "before_cursor_execute", log)
        try:
            cards = service.suggestions(s, viewer, limit=5)
        finally:
            event.remove(engine, "before_cursor_execute", log)
    assert cards, "the setup should produce suggestions"
    viewer_loads = [st for st, p in seen if viewer in str(p) and " IN (" not in st]
    assert len(viewer_loads) <= 1, f"viewer loaded {len(viewer_loads)} times"

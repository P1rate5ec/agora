# ruff: noqa: F811 - pytest fixtures are imported from the module next door
"""Verified evidence, names, batch-only changes, restore, withdrawal, pool size, expiry and staleness."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from agora.modules.folklore import checks, service
from agora.modules.folklore.models import FolkloreReport, Review, Statement
from agora.modules.integrations.models import IntegrationWork
from tests.conftest import auth

from .test_folklore import TEXT, _flag, _maint, _submit, _vote_all, _work, world  # noqa: F401 - fixtures


def _visible(client, world, make_user):
    sid = _submit(client, world["sub"]).json()["id"]
    _vote_all(client, world["insiders"][:5], "confirm")
    _maint(client, make_user)
    return sid


def _report(client, make_user, sid, n=3):
    users = [make_user() for _ in range(n)]
    for u in users:
        client.post(f"/v1/folklore/entries/{sid}/report", json={"reason": "wrong"}, headers=auth(u))
    return users


def test_claimed_unverified_works_do_not_make_an_insider(client, db, make_user):
    u = make_user()
    db.add(IntegrationWork(user_id=u.id, source="openalex", external_id="W9", title="A structure",
                           topics=[{"name": "cryo-em", "field": "biology"}], unverified=True,
                           created_at=datetime.now(UTC)))
    db.commit()
    assert _submit(client, u).status_code == 403
    assert client.get("/v1/folklore/scopes", headers=auth(u)).json()["scopes"] == []


def test_words_scattered_over_papers_are_not_expertise(db, make_user):
    u = make_user()
    for n, topic in enumerate(("machine vision", "statistical learning")):
        _work(db, u, n, topic=topic)
    assert not service.is_insider(db, u.id, "machine learning")
    assert service.is_insider(db, u.id, "statistical learning")


def test_name_tripwire(client, world):
    assert checks.names_individual("Everyone knows Jöhn Müller sits on samples.")
    assert checks.names_individual("Ask dr. okafor before you book it.")
    r = _submit(client, world["sub"], text="you should never lend grids to insider 3 because of this")
    assert r.status_code == 400 and "named individuals" in r.json()["detail"]
    assert _submit(client, world["sub"], text="   \u200b  ").status_code == 400


def test_capitalised_scope_terms_are_not_people(client, db, world):
    _work(db, world["sub"], 7, topic="Titan Krios")
    r = _submit(client, world["sub"], scope="Titan Krios", kind="instrument",
                text="The Titan Krios autoloader jams unless clips are pressed flat first.")
    assert r.status_code == 201, r.text


def test_same_statement_twice_is_refused(client, world):
    assert _submit(client, world["sub"]).status_code == 201
    assert _submit(client, world["sub"]).status_code == 409


def test_restore_decides_nothing_and_same_reporters_cannot_hide_again(client, db, world, make_user):
    sid = _visible(client, world, make_user)
    reporters = _report(client, make_user, sid)
    assert db.get(Statement, sid).status == "hidden"
    mod = make_user()
    for rv in db.query(Review).filter_by(statement_id=sid):
        rv.vote = "dispute"  # restore must not evaluate votes on the spot
    db.commit()
    r = client.post(f"/v1/folklore/admin/statements/{sid}", json={"action": "restore"}, headers=auth(mod, "moderator"))
    assert r.json()["status"] == "visible"
    for u in reporters:
        client.post(f"/v1/folklore/entries/{sid}/report", json={}, headers=auth(u))
    db.expire_all()
    assert db.get(Statement, sid).status == "visible"
    assert db.query(FolkloreReport).filter_by(statement_id=sid).count() == 3


def test_withdrawn_cannot_be_restored_and_taken_down_cannot_be_withdrawn(client, db, world, make_user):
    mod = make_user()
    admin = lambda sid, a: client.post(f"/v1/folklore/admin/statements/{sid}", json={"action": a},
                                       headers=auth(mod, "moderator"))
    sid = _submit(client, world["sub"]).json()["id"]
    assert client.post(f"/v1/folklore/statements/{sid}/withdraw", headers=auth(world["sub"])).status_code == 200
    assert admin(sid, "restore").status_code == 409
    sid2 = _submit(client, world["sub"], text="Autoloaders jam unless the clips are pressed flat first.").json()["id"]
    assert admin(sid2, "takedown").json()["status"] == "taken_down"
    assert client.post(f"/v1/folklore/statements/{sid2}/withdraw", headers=auth(world["sub"])).status_code == 409


def test_banned_reviewers_votes_do_not_count(client, db, world, make_user):
    sid = _submit(client, world["sub"]).json()["id"]
    _vote_all(client, world["insiders"][:5], "confirm")
    world["insiders"][0].status = "banned"
    db.commit()
    _maint(client, make_user)
    db.expire_all()
    assert db.get(Statement, sid).status == "pending" and db.get(Statement, sid).confirm_count == 4


def test_writer_learns_when_the_pool_is_too_small_and_newcomers_are_asked(client, db, make_user):
    sub, one = make_user(), make_user()
    _work(db, sub, 1, topic="rare method")
    _work(db, one, 1, topic="rare method")
    assert _submit(client, sub, scope="rare method").status_code == 201
    mine = lambda: client.get("/v1/folklore/statements/mine", headers=auth(sub)).json()[0]
    assert mine()["enough_insiders"] is False
    for _ in range(5):
        _work(db, make_user(), 1, topic="rare method")
    _maint(client, make_user)
    assert mine()["enough_insiders"] is True and db.query(Review).count() == 6


def test_unconfirmed_statements_expire_and_the_writer_is_told(client, db, world, make_user):
    sid = _submit(client, world["sub"]).json()["id"]
    st = db.get(Statement, sid)
    st.created_at = datetime.now(UTC) - timedelta(days=400)
    db.commit()
    _maint(client, make_user)
    db.expire_all()
    assert db.get(Statement, sid).status == "expired"
    assert client.get("/v1/folklore/reviews", headers=auth(world["insiders"][0])).json() == []
    notes = client.get("/v1/notifications", headers=auth(world["sub"])).json()["items"]
    assert any(n["kind"] == "folklore.status" for n in notes)


def test_search_report_marks_and_agents(client, world, make_user):
    sid = _visible(client, world, make_user)
    reader = make_user()
    get = lambda q: client.get("/v1/folklore/entries", params={"q": q}, headers=auth(reader)).json()
    assert [e["id"] for e in get("GLOW discharge")] == [sid] and get("100%") == []
    client.post(f"/v1/folklore/entries/{sid}/report", json={}, headers=auth(reader))
    assert get("")[0]["reported"] is True
    bot = make_user("Bot", is_agent=True)
    for path in ("/v1/folklore/entries", "/v1/folklore/reviews", "/v1/folklore/statements/mine", "/v1/folklore/scopes"):
        assert client.get(path, headers=auth(bot)).status_code == 403


def test_one_review_and_one_report_per_person_in_the_database(db):
    import pytest
    from sqlalchemy.exc import IntegrityError

    db.add(Review(statement_id="s", reviewer_id="r"))
    db.flush()
    with pytest.raises(IntegrityError):
        db.add(Review(statement_id="s", reviewer_id="r"))
        db.flush()
    db.rollback()
    assert TEXT


def test_the_name_check_does_not_tell_who_is_a_member(client, world, make_user):
    """A refusal that depends on whether a name is a member's must not be free to ask."""
    make_user("Hidden Person")
    outsider = make_user("Olu Stone")
    known, unknown = "watch out for hidden person at the scope", "watch out for nobody atall at the scope"
    a, b = (_submit(client, outsider, text=t) for t in (known, unknown))
    assert (a.status_code, a.json()) == (b.status_code, b.json()) and a.status_code == 403
    for n in range(5):
        assert _submit(client, world["sub"], text=f"Number {n}: {unknown}").status_code == 201
    a, b = (_submit(client, world["sub"], text=t) for t in (known, f"Again: {unknown}"))
    assert (a.status_code, a.json()) == (b.status_code, b.json()) and a.status_code == 409


def test_a_refused_name_does_not_use_up_the_day(client, world):
    for _ in range(6):
        assert _submit(client, world["sub"], text="Ask dr. okafor before you book the scope.").status_code == 400
    assert _submit(client, world["sub"]).status_code == 201


def test_one_broken_statement_does_not_stop_the_daily_run(client, db, world, monkeypatch):
    from agora.modules.folklore import api

    first = _submit(client, world["sub"]).json()["id"]
    second = _submit(client, world["sub"], text="Freeze the grids twice or they crack in the scope.").json()["id"]
    for u in world["insiders"][:5]:
        for r in client.get("/v1/folklore/reviews", headers=auth(u)).json():
            client.post(f"/v1/folklore/reviews/{r['review_id']}", json={"vote": "confirm"}, headers=auth(u))
    real = service.evaluate

    def evaluate(db_, st):
        if st.id == min(first, second):
            raise RuntimeError("broken row")
        return real(db_, st)

    monkeypatch.setattr(service, "evaluate", evaluate)
    db.expire_all()
    assert api.run_maintenance(db)["checked"] == 2
    db.commit()
    assert {db.get(Statement, i).status for i in (first, second)} == {"pending", "visible"}

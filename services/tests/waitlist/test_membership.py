"""The waitlist entry does not outlive its purpose: gone when the person joins, erased and exported with the account,
and confirmed addresses are deleted after a period once one is set."""
from datetime import timedelta

import pytest
from sqlalchemy import select

from agora.core import events
from agora.core.ids import utcnow
from agora.modules.account import api as account
from agora.modules.waitlist import api, membership, service, wording
from agora.modules.waitlist.models import WaitlistCounter, WaitlistEntry


@pytest.fixture(autouse=True)
def _open(monkeypatch):
    monkeypatch.setenv("AGORA_WAITLIST_OPEN", "1")


def _join(db, *emails: str, confirmed_days_ago: int | None = None) -> None:
    for e in emails:
        service.join(db, e, "other", "History of maps", True, wording.CURRENT_CONSENT)
        if confirmed_days_ago is not None:
            row = db.scalar(select(WaitlistEntry).where(WaitlistEntry.email == e))
            row.status, row.confirmed_at = "confirmed", utcnow() - timedelta(days=confirmed_days_ago)
    db.commit()


def _left(db) -> set[str]:
    db.expire_all()
    return set(db.scalars(select(WaitlistEntry.email)))


def _count(db, name: str) -> int:
    return db.scalar(select(WaitlistCounter.value).where(WaitlistCounter.name == name)) or 0


def test_joining_agora_removes_the_entry(db, make_user):
    u = make_user("Ada", email="Ada@Example.org")
    _join(db, "ada@example.org", "other@example.org")
    events.publish(db, "user.age_checked", {"user_id": u.id, "adult": True})
    db.commit()
    assert _left(db) == {"other@example.org"} and _count(db, "joined") == 1


def test_signing_in_without_the_check_keeps_the_place(db, make_user):
    u = make_user("Ada", email="ada@example.org")
    _join(db, "ada@example.org")
    events.publish(db, "user.created", {"user_id": u.id})
    db.commit()
    assert _left(db) == {"ada@example.org"}


def test_mark_joined_answers_whether_there_was_one(db):
    _join(db, "ada@example.org")
    assert api.mark_joined(db, " ADA@example.org ") is True
    assert api.mark_joined(db, "ada@example.org") is False
    assert api.mark_joined(db, None) is False and api.mark_joined(db, "not an address") is False


def test_account_deletion_erases_the_entry(db, make_user):
    u = make_user("Ada", email="ada@example.org")
    _join(db, "ada@example.org", "other@example.org", confirmed_days_ago=1)
    assert account.delete_account(db, u.id)
    db.commit()
    assert _left(db) == {"other@example.org"} and _count(db, "erased") == 1
    step = [s for s in account.erasure_status(db, u.id)["steps"] if "waitlist" in s["step"]]
    assert [s["status"] for s in step] == ["done"]


def test_the_export_holds_the_members_own_entry_only(db, make_user):
    from agora.modules.account import service as account_service

    u, v = make_user("Ada", email="ada@example.org"), make_user("Lin", email="lin@example.org")
    _join(db, "ada@example.org", confirmed_days_ago=2)
    e = account_service.collect_export(db, u.id)["modules"]["waitlist"]["entry"]
    assert e["email"] == "ada@example.org" and e["field_other"] == "History of maps" and e["confirmed"] is True
    assert "may e-mail me" in e["consent_text"] and "token" not in str(e)
    nothing = {"entry": None, "invite": None}
    assert api.export_user_data(db, v.id) == nothing and api.export_user_data(db, "nobody") == nothing


def test_retention_keeps_by_default_and_deletes_after_the_set_period(db, monkeypatch):
    _join(db, "old@example.org", confirmed_days_ago=400)
    _join(db, "new@example.org", confirmed_days_ago=10)
    _join(db, "pending@example.org")
    assert membership.retention(db) == {"joined": 0, "retired": 0} and len(_left(db)) == 3
    monkeypatch.setenv("AGORA_WAITLIST_CONFIRMED_DAYS", "365")
    assert membership.retention(db)["retired"] == 1
    db.commit()
    assert _left(db) == {"new@example.org", "pending@example.org"} and _count(db, "retired") == 1


def test_the_daily_job_also_catches_people_who_are_members_already(db, make_user):
    make_user("Ada", email="Ada@Example.org", age_checked=True)
    make_user("Waiting", email="waiting@example.org", age_checked=False)
    _join(db, "ada@example.org", "waiting@example.org")
    assert membership.retention(db)["joined"] == 1
    db.commit()
    assert _left(db) == {"waiting@example.org"}


def test_the_jobs_are_registered():
    from agora import jobs

    assert "waitlist.retention" in {n for n, *_ in api.PERIODIC_JOBS} and jobs is not None

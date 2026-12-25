"""Data-protection work goes on while a feature is off: retention jobs delete what has expired, and the record of when a
group allowed AI is kept."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from agora import worker
from agora.core import events, release
from agora.core import groups as core_groups
from agora.jobs import Job, all_jobs


def test_retention_jobs_of_off_modules_run(launch, db):
    from agora.modules.outsideear.models import Conversation, EarMessage
    from agora.modules.securemsg.models import SecuremsgDelivery, SecuremsgMessage

    past, later = datetime.now(UTC) - timedelta(days=1), datetime.now(UTC) + timedelta(days=5)
    for n, when in enumerate((past, later)):
        db.add(SecuremsgMessage(id=f"m{n}", conv_id="c", msg_id=f"x{n}", sender_user_id="s", sender_device_id="sd", mode="openpgp",
                                header={}, ciphertext="x", expires_at=when))
        db.add(SecuremsgDelivery(message_id=f"m{n}", recipient_user_id="u", recipient_device_id="d", expires_at=when))
        c = Conversation(request_id=f"r{n}", requester_id="a", adviser_id="b", requester_pid="p1", adviser_pid="p2",
                         month="2026-01", expires_at=when)
        db.add(c)
        db.flush()
        db.add(EarMessage(conversation_id=c.id, author_pid="p1", body_enc="x", created_at=past))
    db.commit()
    jobs = [j for j in all_jobs() if j.name in release.ALWAYS_JOBS]
    assert {"outsideear.purge_expired", "securemsg.purge_expired"} <= {j.name for j in jobs}
    assert not any(release.is_running(release.job_module(j)) for j in jobs)
    out = worker.run_pass(datetime.now(UTC), "w1", jobs, threads=1)
    assert set(out.values()) == {"ok"}, out
    db.expire_all()
    assert db.query(SecuremsgDelivery).count() == 1 and db.query(EarMessage).count() == 1


def test_a_listed_job_is_allowed_under_its_exact_name_only(launch):
    for name, allowed in (("byoagent.purge_expired", True), ("agents.purge_expired", True),
                          ("byoagent.purge_everything", False), ("bots.purge_expired", False)):
        assert release.job_allowed(Job(name, lambda db: 0, 60, source="x")) is allowed, name
    assert {n.split(".")[0] for n in release.ALWAYS_JOBS} <= set(release.state().modules)


def test_listed_jobs_and_handlers_that_do_not_exist_are_ignored(launch, monkeypatch):
    monkeypatch.setattr(release, "ALWAYS_JOBS", release.ALWAYS_JOBS | {"vault.no_such_job"})
    monkeypatch.setattr(release, "ALWAYS_HANDLERS", release.ALWAYS_HANDLERS | {"agora.modules.vault.handlers:nope"})
    assert "vault.no_such_job" not in {j.name for j in all_jobs()}
    out = worker.run_pass(datetime(2027, 1, 4, tzinfo=UTC), "w1", threads=1)
    assert "error" not in out.values(), {k: v for k, v in out.items() if v == "error"}


def test_outside_ear_retention_function_is_not_refused_while_off(launch, db):
    from agora.modules.outsideear import api

    assert not release.is_running("outsideear") and api.purge_expired(db) == 0


def test_the_ai_consent_window_is_recorded_while_agents_is_off(launch, db, make_user):
    from agora.modules.agents import consent

    owner = make_user("Owner", age_checked=True)
    g = core_groups.create_group(db, owner.id, "Lab")
    g.created_at = datetime.now(UTC) - timedelta(days=30)
    g.ai_policy = "humans_only"
    db.flush()
    events.publish(db, "group.ai_policy_changed", {"group_id": g.id, "ai_policy": "humans_only"})
    assert consent.window(db, g.id).ai_since is None
    g.ai_policy = "read"
    events.publish(db, "group.ai_policy_changed", {"group_id": g.id, "ai_policy": "read"})
    assert not release.is_running("agents")
    since = consent.ai_since(db, g)
    assert since is not None and datetime.now(UTC) - since < timedelta(minutes=5)  # not the group's creation date


def test_a_scheduled_deletion_withdraws_connected_ais_while_off(launch, db, make_user):
    from agora.modules.byoagent import service

    owner = make_user("Owner", age_checked=True, adult_confirmed=True)
    agent = service.create_agent(db, owner.id, "App")
    events.publish(db, "account.deletion_scheduled", {"user_id": owner.id, "at": "2027-01-01T00:00:00+00:00"})
    assert agent.status == "revoked"

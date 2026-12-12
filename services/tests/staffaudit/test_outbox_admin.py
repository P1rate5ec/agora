"""Kimi H1 ops gap: staff list and replay dead side-effect rows; money kinds are quarantined."""
from sqlalchemy import select

from agora.core import sideeffects
from agora.core.sideeffects import SideEffect
from agora.modules.staffaudit.models import StaffAccess
from tests.conftest import auth


def _dead(db, kind, key="k", payload=None):
    row = SideEffect(kind=kind, key=key, payload=payload or {"secret": "do-not-show"}, status="dead", attempts=8,
                     last_error="boom")
    db.add(row)
    db.commit()
    return row.id


def test_counts_by_kind_without_payloads_admin_only(client, db, make_user):
    admin, mod, member = make_user("A"), make_user("M"), make_user("U")
    _dead(db, "chat.add_members", "a")
    _dead(db, "chat.add_members", "b")
    _dead(db, "escrow.card_payout", "c")
    r = client.get("/v1/staffaudit/outbox/dead", headers=auth(admin, "admin"))
    assert r.status_code == 200, r.text
    body = r.json()
    kinds = {k["kind"]: k for k in body["kinds"]}
    assert body["total"] == 3 and kinds["chat.add_members"]["dead"] == 2
    assert kinds["chat.add_members"]["replayable"] is True and kinds["escrow.card_payout"]["replayable"] is False
    assert "do-not-show" not in r.text and "boom" not in r.text
    assert client.get("/v1/staffaudit/outbox/dead", headers=auth(mod, "moderator")).status_code == 403
    assert client.get("/v1/staffaudit/outbox/dead", headers=auth(member)).status_code == 403


def test_replay_moves_to_pending_and_is_audited(client, db, make_user):
    admin = make_user("A")
    rid = _dead(db, "chat.add_members")
    r = client.post(f"/v1/staffaudit/outbox/dead/{rid}/replay", headers=auth(admin, "admin"))
    assert r.status_code == 200, r.text
    db.expire_all()
    row = db.get(SideEffect, rid)
    assert row.status == "pending" and row.attempts == 0
    acts = db.execute(select(StaffAccess).where(StaffAccess.action == "staffaudit.outbox_replay")).scalars().all()
    assert len(acts) == 1 and acts[0].staff_user_id == admin.id and acts[0].resource_id == rid
    # not dead any more: a second replay is a 404
    assert client.post(f"/v1/staffaudit/outbox/dead/{rid}/replay", headers=auth(admin, "admin")).status_code == 404


def test_money_kinds_are_quarantined(client, db, make_user, monkeypatch):
    admin = make_user("A")
    monkeypatch.setattr(sideeffects, "_isolated", {"custom.isolated"})
    for kind in ("escrow.card_payout", "payments.credit", "custom.isolated"):
        rid = _dead(db, kind, key=kind)
        r = client.post(f"/v1/staffaudit/outbox/dead/{rid}/replay", headers=auth(admin, "admin"))
        assert r.status_code == 409
        assert "quarantined" in r.json()["detail"] or kind == "custom.isolated"  # not on the replay allowlist
        db.expire_all()
        assert db.get(SideEffect, rid).status == "dead"
    assert db.execute(select(StaffAccess).where(StaffAccess.action == "staffaudit.outbox_replay")).first() is None


def test_member_cannot_replay(client, db, make_user):
    rid = _dead(db, "chat.add_members")
    assert client.post(f"/v1/staffaudit/outbox/dead/{rid}/replay", headers=auth(make_user("U"))).status_code == 403


def test_watch_job_is_registered_and_counts(db, caplog):
    from agora.jobs import all_jobs
    from agora.modules.staffaudit import api
    assert "staffaudit.dead_letter_watch" in {j.name for j in all_jobs()}
    _dead(db, "chat.add_members")
    with caplog.at_level("WARNING", logger="agora.staffaudit"):
        assert api.dead_letter_watch(db) == {"dead": 1}
    assert "chat.add_members" in caplog.text and "do-not-show" not in caplog.text


def test_only_idempotent_kinds_replay_and_never_twice(client, db, make_user):
    """Review L9: an allowlist of state-setting kinds; a DM, event re-run or paid resource is never replayed, and a row
    whose intent was queued again and ran is not replayed either."""
    admin = make_user("A")
    for kind in ("requests.intro_dm", "events.retry_handler", "workspaces.create_instance"):
        rid = _dead(db, kind, key=kind)
        r = client.post(f"/v1/staffaudit/outbox/dead/{rid}/replay", headers=auth(admin, "admin"))
        assert r.status_code == 409, kind
    kinds = {k["kind"]: k for k in client.get("/v1/staffaudit/outbox/dead", headers=auth(admin, "admin")).json()["kinds"]}
    assert kinds["requests.intro_dm"]["replayable"] is False
    rid = _dead(db, "moderation.chat_block", key="block:a:b")
    db.add(SideEffect(kind="moderation.chat_block", key="block:a:b", payload={}, status="done", attempts=1))
    db.commit()
    r = client.post(f"/v1/staffaudit/outbox/dead/{rid}/replay", headers=auth(admin, "admin"))
    assert r.status_code == 409 and "again" in r.json()["detail"]
    db.expire_all()
    assert db.get(SideEffect, rid).status == "dead"


def test_no_core_private_names_are_used():
    import inspect

    from agora.modules.staffaudit import outbox_admin

    src = inspect.getsource(outbox_admin)
    assert "sideeffects._" not in src

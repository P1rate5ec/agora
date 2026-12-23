"""Staff lists of the feature modules: what waits is listed, nobody who wrote or reported is named, reads are logged."""
from sqlalchemy import select

from agora.modules.staffaudit.models import StaffAccess
from tests.conftest import auth


def _logged(db, action: str) -> int:
    db.expire_all()
    return len(db.scalars(select(StaffAccess).where(StaffAccess.action == action)).all())


def test_business_orgs_and_plan_requests(client, db, make_user):
    owner, mod, admin = make_user("O"), make_user("M"), make_user("A")
    slug = client.post("/v1/business/orgs", json={"name": "Northwind Bio"}, headers=auth(owner)).json()["slug"]
    r = client.post(f"/v1/business/orgs/{slug}/plan-requests", json={"plan": "startup_plus"}, headers=auth(owner))
    assert r.status_code == 201, r.text
    orgs = client.get("/v1/business/admin/orgs", headers=auth(mod, "moderator")).json()
    assert [o["slug"] for o in orgs] == [slug]
    assert client.get("/v1/business/admin/plan-requests", headers=auth(mod, "moderator")).status_code == 403
    reqs = client.get("/v1/business/admin/plan-requests", headers=auth(admin, "admin")).json()
    assert reqs[0]["plan"] == "startup_plus" and reqs[0]["current_plan"] == "startup_free"
    client.post(f"/v1/business/admin/orgs/{slug}/plan", json={"plan": "startup_plus", "reason": "invoice paid"},
                headers=auth(admin, "admin"))
    assert client.get("/v1/business/admin/plan-requests", headers=auth(admin, "admin")).json() == []
    client.post(f"/v1/business/admin/orgs/{slug}/status", json={"status": "suspended", "reason": "fake site"},
                headers=auth(mod, "moderator"))
    assert client.get("/v1/business/admin/orgs?show=unverified", headers=auth(mod, "moderator")).json() == []
    assert len(client.get("/v1/business/admin/orgs?show=suspended", headers=auth(mod, "moderator")).json()) == 1
    assert _logged(db, "business.set_plan") == 1 and _logged(db, "business.set_status") == 1


def test_reported_surveys(client, db, make_user):
    from agora.modules.surveys.models import Survey

    mod, owner = make_user("M"), make_user("O")
    rows = [Survey(owner_id=owner.id, title=t, status=s, reports=n, salt="s") for t, s, n in
            (("quiet", "live", 0), ("one report", "live", 1), ("paused", "paused", 5), ("gone", "removed", 9))]
    db.add_all(rows)
    db.commit()
    r = client.get("/v1/surveys/moderation/queue", headers=auth(mod, "moderator"))
    assert [x["title"] for x in r.json()] == ["paused", "one report"], r.text
    assert owner.id not in r.text
    r = client.post(f"/v1/surveys/{rows[2].id}/moderate", json={"action": "restore", "note": "checked"},
                    headers=auth(mod, "moderator"))
    assert r.json()["status"] == "live" and _logged(db, "surveys.restore") == 1


def test_desks_and_reported_questions(client, db, make_user):
    from agora.modules.frontdesk.models import Desk, DeskQuestion

    mod, owner, asker = make_user("M"), make_user("O"), make_user("Q")
    d = Desk(paper_key="doi:10.1/x", slug="x", title="A paper", owner_id=owner.id, status="pending_verification")
    db.add(d)
    db.flush()
    db.add_all([DeskQuestion(desk_id=d.id, asker_id=asker.id, text="reported text", published=True, report_count=2),
                DeskQuestion(desk_id=d.id, asker_id=asker.id, text="private question", published=False, report_count=1)])
    db.commit()
    h = auth(mod, "moderator")
    assert [x["id"] for x in client.get("/v1/frontdesk/staff/desks", headers=h).json()] == [d.id]
    r = client.get("/v1/frontdesk/staff/questions", headers=h)
    assert [x["text"] for x in r.json()] == ["reported text"] and asker.id not in r.text
    client.post(f"/v1/frontdesk/desks/{d.id}/questions/{r.json()[0]['id']}/hide", headers=h)
    assert client.get("/v1/frontdesk/staff/questions", headers=h).json() == []
    client.post(f"/v1/frontdesk/desks/{d.id}/verify", headers=h)
    assert client.get("/v1/frontdesk/staff/desks", headers=h).json() == []


def test_hidden_folklore_entries(client, db, make_user, monkeypatch):
    from agora.modules.folklore.models import FolkloreReport, Statement

    monkeypatch.setenv("AGORA_FLAG_FOLKLORE", "1")
    mod, writer, reporter = make_user("M"), make_user("W"), make_user("R")
    st = Statement(scope_kind="method", scope_name="cryo-em", text="Always thaw twice", submitter_id=writer.id, status="hidden")
    db.add(st)
    db.flush()
    db.add(FolkloreReport(statement_id=st.id, reporter_id=reporter.id, reason="defamatory"))
    db.commit()
    r = client.get("/v1/folklore/admin/statements", headers=auth(mod, "moderator"))
    assert r.json()[0]["reports"] == 1 and r.json()[0]["reasons"] == ["defamatory"], r.text
    assert writer.id not in r.text and reporter.id not in r.text


def test_reputation_actions_are_logged(client, db, make_user):
    mod, u = make_user("M"), make_user("U")
    h = auth(mod, "moderator")
    client.get(f"/v1/reputation/admin/users/{u.id}/credits", headers=h)
    client.post(f"/v1/reputation/admin/users/{u.id}/review", json={"value": True}, headers=h)
    assert _logged(db, "reputation.credits_view") == 1 and _logged(db, "reputation.under_review_on") == 1


def test_ai_budget_can_be_read_before_it_is_set(client, db, make_user):
    admin, u = make_user("A"), make_user("U")
    url = f"/v1/agents/budgets/owner/{u.id}"
    before = client.get(url, headers=auth(admin, "admin")).json()
    assert set(before) == {"budget", "used"}
    client.put(url, json={"daily_tokens": 5}, headers=auth(admin, "admin"))
    assert client.get(url, headers=auth(admin, "admin")).json()["budget"]["daily_tokens"] == 5

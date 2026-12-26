"""Reporting something written in a feature: the queue, reading it, removing it, telling the author, the appeal."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from agora.core.ids import utcnow
from agora.core.models import Group, User
from agora.modules.moderation import content, desk
from agora.modules.moderation import service as mod
from agora.modules.moderation.models import ModAction, Removed, Report
from agora.modules.nearmiss.models import NMReport
from agora.modules.notifications.models import NotificationItem
from agora.modules.questions.models import Question
from agora.modules.surveys.models import Survey, SurveyComment, SurveyResponse
from tests.conftest import auth

STAFF = "moderator"


def _comment(db, author, text="You are all fools"):
    s = Survey(owner_id=author.id, title="Sleep and study", status="live", salt="s")
    db.add(s)
    db.flush()
    c = SurveyComment(survey_id=s.id, author_id=author.id, text=text)
    db.add(c)
    db.commit()
    return c


def _report(client, who, target_id, kind="content", reason="harassment", **more):
    return client.post("/v1/moderation/reports", json={"kind": kind, "target_id": target_id, "reason": reason, **more}, headers=auth(who))


def _resolve(client, who, rid, action, note=""):
    return client.post(f"/v1/moderation/queue/{rid}/resolve", json={"action": action, "note": note}, headers=auth(who, STAFF))


def _notices(db, uid):
    db.expire_all()
    return [(n.kind, n.title, n.body) for n in db.scalars(select(NotificationItem).where(NotificationItem.user_id == uid))]


def test_from_report_to_granted_appeal(client, db, make_user):
    author, member, second, staff, other_staff = (make_user() for _ in range(5))
    c = _comment(db, author)
    ref = f"surveys:comment:{c.id}"
    rid = _report(client, member, ref, details="rude").json()["id"]
    twin = _report(client, second, ref).json()["id"]

    row = client.get("/v1/moderation/queue", headers=auth(staff, STAFF)).json()[0]
    assert row["label"] == "Survey comment" and row["target_user_id"] == author.id and row["same"] == 1
    assert row["history"] == {"reports": 2, "removed": 0, "warned": 0, "suspended": 0}
    seen = client.get(f"/v1/moderation/queue/{rid}/content", headers=auth(staff, STAFF)).json()
    assert seen["text"] == [{"name": "text", "text": "You are all fools"}] and seen["state"] == "shown"
    assert client.get(f"/v1/moderation/queue/{rid}/content", headers=auth(member)).status_code == 403

    assert _resolve(client, staff, rid, "remove_content", "Keep it friendly.").status_code == 200
    db.expire_all()
    assert db.get(SurveyComment, c.id).status == "removed"
    assert db.get(Report, twin).status == "resolved"  # one decision about one thing
    told = [n for n in _notices(db, author.id) if n[0] == "moderation.removed"]
    assert len(told) == 1 and "survey comment" in told[0][2] and "harassment" in told[0][2] and "Keep it friendly." in told[0][2]
    assert staff.id not in told[0][2] and member.id not in told[0][2]

    act = client.get("/v1/moderation/me/actions", headers=auth(author)).json()[0]
    assert act["content"]["label"] == "Survey comment"
    ap = client.post(f"/v1/moderation/actions/{act['id']}/appeal", json={"text": "It was a joke"}, headers=auth(author)).json()
    assert client.post(f"/v1/moderation/appeals/{ap['id']}/decide", json={"overturn": True}, headers=auth(staff, STAFF)).status_code == 403
    assert client.post(f"/v1/moderation/appeals/{ap['id']}/decide", json={"overturn": True}, headers=auth(other_staff, STAFF)).status_code == 200
    db.expire_all()
    assert db.get(SurveyComment, c.id).status == "visible"
    assert any(k == "moderation.appeal" and "is back" in b for k, _, b in _notices(db, author.id))
    assert desk.history(db, [author.id])[author.id]["removed"] == 0  # a withdrawn decision does not count


def _group(db, owner, description="Buy my pills"):
    g = Group(name="Sleep lab", description=description, created_by=owner.id)
    db.add(g)
    db.commit()
    return g


def test_removed_words_are_really_gone_and_kept_sealed_for_an_appeal(client, db, make_user):
    author, member, staff = make_user(), make_user(), make_user()
    g = _group(db, author)
    rid = _report(client, member, g.id, "group", "spam").json()["id"]
    assert _resolve(client, staff, rid, "remove_content").status_code == 200
    db.expire_all()
    assert db.get(Group, g.id).description == content.MARK
    held = db.scalars(select(Removed)).one()
    assert held.sealed and "pills" not in held.sealed
    assert content.purge(db, content.restorable_until(db, db.get(Report, rid)) + timedelta(minutes=1)) == {"purged": 1}
    assert held.sealed == ""


def test_a_removed_question_is_not_shown_and_comes_back(client, db, make_user):
    author, member, staff, other = (make_user() for _ in range(4))
    q = Question(author_id=author.id, title="A title", body="Bad words")
    db.add(q)
    db.commit()
    _resolve(client, staff, _report(client, member, q.id, "question").json()["id"], "remove_content")
    assert "Bad words" not in client.get(f"/v1/questions/{q.id}", headers=auth(member)).text
    db.expire_all()  # the removal was another session's: what this one read before is out of date
    act = db.scalars(select(ModAction)).one()
    ap = mod.file_appeal(db, author.id, act.id, "please")
    mod.decide_appeal(db, ap.id, other.id, True)
    db.commit()
    assert "Bad words" in client.get(f"/v1/questions/{q.id}", headers=auth(member)).text


def test_an_open_appeal_keeps_the_copy(client, db, make_user):
    author, member, staff = make_user(), make_user(), make_user()
    rid = _report(client, member, _group(db, author).id, "group").json()["id"]
    _resolve(client, staff, rid, "remove_content")
    act = db.scalars(select(ModAction)).one()
    mod.file_appeal(db, author.id, act.id, "please")
    assert content.purge(db, utcnow() + timedelta(days=99)) == {"purged": 0}


def test_nobody_is_told_of_a_removal_that_did_not_happen(client, db, make_user):
    author, member, staff = make_user(), make_user(), make_user()
    c = _comment(db, author)
    rid = _report(client, member, f"surveys:comment:{c.id}").json()["id"]
    db.delete(db.get(SurveyComment, c.id))
    db.commit()
    assert _resolve(client, staff, rid, "remove_content").status_code == 404
    assert not [n for n in _notices(db, author.id) if n[0].startswith("moderation.")]
    assert db.get(Report, rid).status == "open"
    seen = client.get(f"/v1/moderation/queue/{rid}/content", headers=auth(staff, STAFF)).json()
    assert seen["state"] == "gone"


def test_an_unsigned_author_is_hidden_from_staff_but_the_decision_reaches_them(client, db, make_user):
    author, member, staff = make_user(), make_user(), make_user()
    r = NMReport(filed_by=author.id, group_id="g", title="T", asked="a", did_wrong="b", why_mattered="c", severity="low",
                 test={"prompt": "p"}, audience={"kind": "group", "group_id": "g"}, pool_key="g")
    db.add(r)
    db.commit()
    rid = _report(client, member, f"nearmiss:test:{r.id}").json()["id"]
    row = client.get("/v1/moderation/queue", headers=auth(staff, STAFF)).json()[0]
    assert row["author_hidden"] is True and row["target_user_id"] is None and row["author_name"] is None and row["has_author"]
    done = _resolve(client, staff, rid, "warn")
    assert done.status_code == 200 and author.id not in done.text
    assert author.id not in client.get(f"/v1/moderation/queue/{rid}/content", headers=auth(staff, STAFF)).text
    assert any(n[0] == "moderation.warning" for n in _notices(db, author.id))


def test_an_answer_without_an_author_can_still_be_taken_down(client, db, make_user):
    owner, staff = make_user(), make_user()
    c = _comment(db, owner)
    a = SurveyResponse(survey_id=c.survey_id, respondent_tag="t", seq=1, answers={"q1": "slur"})
    db.add(a)
    db.commit()
    rid = _report(client, owner, f"surveys:answer:{a.id}").json()["id"]
    assert _resolve(client, staff, rid, "warn").status_code == 400
    assert _resolve(client, staff, rid, "remove_content").status_code == 200
    db.expire_all()
    assert "slur" not in str(db.get(SurveyResponse, a.id).answers)


def test_dismissing_shows_again_what_reports_had_hidden(client, db, make_user):
    author, member, staff = make_user(), make_user(), make_user()
    s = Survey(owner_id=author.id, title="Sleep", status="paused", reports=5, salt="s")
    db.add(s)
    db.commit()
    rid = _report(client, member, f"surveys:survey:{s.id}").json()["id"]
    assert _resolve(client, staff, rid, "dismiss").status_code == 200
    db.expire_all()
    assert db.get(Survey, s.id).status == "live" and db.get(Survey, s.id).reports == 0


def test_the_owner_answers_for_their_ai_agent(client, db, make_user):
    owner, member, staff = make_user(), make_user(), make_user()
    bot = User(display_name="Helper", email="bot@example.org", is_agent=True, owner_user_id=owner.id)
    db.add(bot)
    db.commit()
    c = _comment(db, bot)
    rid = _report(client, member, f"surveys:comment:{c.id}").json()["id"]
    _resolve(client, staff, rid, "remove_content")
    assert any(n[0] == "moderation.removed" for n in _notices(db, owner.id))
    act = client.get("/v1/moderation/me/actions", headers=auth(owner)).json()[0]
    assert client.post(f"/v1/moderation/actions/{act['id']}/appeal", json={}, headers=auth(owner)).status_code == 201
    assert client.post(f"/v1/moderation/actions/{act['id']}/appeal", json={}, headers=auth(member)).status_code == 404


def test_unknown_content_and_switched_off_features_answer_the_same(client, db, make_user, monkeypatch):
    author, member = make_user(), make_user()
    c = _comment(db, author)
    for ref in ("surveys:comment:nope", "nothing:here:1", "surveys", "surveys:prefs:1"):
        assert _report(client, member, ref).status_code == 404, ref
    monkeypatch.setattr(content.release, "is_running", lambda m: m != "surveys")
    assert _report(client, member, f"surveys:comment:{c.id}").status_code == 404


def test_my_reports_name_the_thing_and_never_its_author(client, db, make_user):
    author, member = make_user(), make_user()
    c = _comment(db, author)
    _report(client, member, f"surveys:comment:{c.id}")
    mine = client.get("/v1/moderation/reports/mine", headers=auth(member))
    assert mine.json()[0]["label"] == "Survey comment" and author.id not in mine.text


def test_what_waits_for_a_second_person(client, db, make_user):
    author, member, staff, other = (make_user() for _ in range(4))
    rid = _report(client, member, author.id, "user").json()["id"]
    _resolve(client, staff, rid, "suspend")
    assert [(w["kind"], w["mine"]) for w in desk.second_person(db, staff.id)] == [("suspend", True)]
    assert [(w["kind"], w["mine"]) for w in desk.second_person(db, other.id)] == [("suspend", False)]
    today = client.get("/v1/staffaudit/today", headers=auth(staff, STAFF)).json()
    assert today["second_person"][0]["report_id"] == rid
    assert today["safeguards"] == {"freeze": False, "evidence": False, "pictures": False}  # off until the founder decides
    assert {q["key"] for q in today["queues"]} >= {"reports", "appeals", "privacy", "tickets"}
    assert client.get("/v1/staffaudit/today", headers=auth(member)).status_code == 403


def test_urgent_reports_come_first(client, db, make_user):
    a, b, member, staff = (make_user() for _ in range(4))
    _report(client, member, a.id, "user", "spam")
    urgent = _report(client, member, b.id, "user", "minor").json()["id"]
    rows = client.get("/v1/moderation/queue", headers=auth(staff, STAFF)).json()
    assert rows[0]["id"] == urgent and rows[0]["urgent"] is True


def test_erasing_an_account_takes_the_kept_copies(client, db, make_user):
    author, member, staff = make_user(), make_user(), make_user()
    _resolve(client, staff, _report(client, member, _group(db, author).id, "group").json()["id"], "remove_content")
    assert db.scalars(select(Removed)).all()
    mod.erase_user(db, author.id)
    assert not db.scalars(select(Removed)).all()

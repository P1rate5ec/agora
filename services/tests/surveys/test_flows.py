"""Drafts, duplicate, extend, answered list, closing on time, caps, payment edges and input limits."""
from datetime import timedelta

import pytest
from sqlalchemy import select

from agora.core import groups as cg
from agora.core import release
from agora.core.ids import utcnow
from agora.modules.surveys import api, results
from agora.modules.surveys.models import Survey
from tests.conftest import auth
from tests.surveys.test_surveys import _answer, _backdate_start, _draft, _fund, _old, _opt_in

POLL_Q = [{"type": "single", "text": "Today?", "options": ["yes", "no"]}]


def _poll(client, db, make_user, publish=True):
    owner, member = make_user("o"), make_user("m")
    gid = cg.create_group(db, "Lab", owner.id, [member.id]).id
    db.commit()
    sid = client.post("/v1/surveys", json={"audience": "group", "group_id": gid, "title": "Lunch?",
                                           "questions": POLL_Q}, headers=auth(owner)).json()["id"]
    if publish:
        assert client.post(f"/v1/surveys/{sid}/publish", headers=auth(owner)).status_code == 200
    return owner, member, sid


def _get(client, owner, sid):
    return client.get(f"/v1/surveys/{sid}", headers=auth(owner)).json()


@pytest.mark.parametrize("question", [
    {"type": "single", "text": "Q", "options": "ab"},
    {"type": "single", "text": "Q", "options": ["a", "a"]},
    {"type": "scale", "text": "Q", "min": "low", "max": 5},
    {"type": "number", "text": "Q", "min": "1"},
    {"type": "number", "text": "Q", "min": 5, "max": 1},
    {"type": "single", "id": "=cmd|x", "text": "Q", "options": ["a", "b"]},
    {"type": ["x"], "text": "Q"},
])
def test_bad_questions_are_refused_not_crashed(client, make_user, question):
    r = client.post("/v1/surveys", json={"title": "Bad", "questions": [question]}, headers=auth(make_user()))
    assert r.status_code == 400, r.text


def test_bad_answers_are_refused_not_crashed(client, db, make_user):
    _, member, sid = _poll(client, db, make_user)
    client.get(f"/v1/surveys/{sid}/take", headers=auth(member))
    _backdate_start(db, sid)
    for bad in ({"q1": "maybe"}, {"q1": ["yes"]}, {"q1": {"a": 1}}, {}):
        r = client.post(f"/v1/surveys/{sid}/answers", json={"answers": bad}, headers=auth(member))
        assert r.status_code == 400 and "Today?" in r.json()["detail"], r.text


def test_edit_duplicate_and_drafts_only(client, db, make_user):
    owner, _, sid = _poll(client, db, make_user, publish=False)
    r = client.patch(f"/v1/surveys/{sid}", json={"title": "Dinner?", "description": None}, headers=auth(owner))
    assert r.status_code == 200 and r.json()["title"] == "Dinner?" and r.json()["description"] == ""
    client.post(f"/v1/surveys/{sid}/publish", headers=auth(owner))
    assert client.patch(f"/v1/surveys/{sid}", json={"title": "x y z"}, headers=auth(owner)).status_code == 409
    copy = client.post(f"/v1/surveys/{sid}/duplicate", headers=auth(owner))
    assert copy.status_code == 201 and copy.json()["status"] == "draft" and copy.json()["title"] == "Dinner? (copy)"
    assert copy.json()["questions"] == r.json()["questions"] and copy.json()["paid"] is False
    assert client.post(f"/v1/surveys/{sid}/duplicate", headers=auth(make_user())).status_code == 404


def test_extend_poll_but_not_paid_survey_and_close_on_time(client, db, make_user, monkeypatch):
    owner, member, sid = _poll(client, db, make_user)
    before = _get(client, owner, sid)["closes_at"]
    r = client.post(f"/v1/surveys/{sid}/extend", json={"days": 30}, headers=auth(owner))
    assert r.status_code == 200 and r.json()["closes_at"] > before
    assert client.post(f"/v1/surveys/{sid}/extend", json={"days": 60}, headers=auth(owner)).status_code == 400
    monkeypatch.setenv("AGORA_SURVEYS_PRICE_MINOR", "0")
    other = _old(make_user, "researcher")
    paid = _draft(client, other)
    client.post(f"/v1/surveys/{paid}/publish", headers=auth(other))
    assert client.post(f"/v1/surveys/{paid}/extend", json={"days": 5}, headers=auth(other)).status_code == 409
    # Time is up: closed at once, without waiting for the job.
    row = db.execute(select(Survey).where(Survey.id == sid)).scalar_one()
    row.closes_at = utcnow() - timedelta(minutes=1)
    db.commit()
    assert client.get(f"/v1/surveys/{sid}/take", headers=auth(member)).status_code == 404
    assert _get(client, owner, sid)["status"] == "closed"
    assert api.close_due(db) == 0


def test_answered_list_allows_withdrawing_later(client, db, make_user):
    _, member, sid = _poll(client, db, make_user)
    client.get(f"/v1/surveys/{sid}/take", headers=auth(member))
    _backdate_start(db, sid)
    client.post(f"/v1/surveys/{sid}/answers", json={"answers": {"q1": "yes"}}, headers=auth(member))
    assert client.get(f"/v1/surveys/{sid}/take", headers=auth(member)).status_code == 409
    mine = client.get("/v1/surveys/answered", headers=auth(member)).json()
    assert [(m["id"], m["can_withdraw"]) for m in mine] == [(sid, True)]
    assert client.delete(f"/v1/surveys/{sid}/answers/mine", headers=auth(member)).status_code == 200
    assert client.get("/v1/surveys/answered", headers=auth(member)).json() == []


def test_response_cap(client, db, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_SURVEYS_PRICE_MINOR", "0")
    owner = _old(make_user, "owner")
    sid = _draft(client, owner)
    client.post(f"/v1/surveys/{sid}/publish", headers=auth(owner))
    db.execute(select(Survey).where(Survey.id == sid)).scalar_one().max_responses = 1
    db.commit()
    a, b = _old(make_user, "a"), _old(make_user, "b")
    _opt_in(client, a)
    _opt_in(client, b)
    client.get(f"/v1/surveys/{sid}/take", headers=auth(b))
    _answer(client, db, a, sid)
    r = client.post(f"/v1/surveys/{sid}/answers", json={"consent": True, "answers": {"q1": "yes", "q2": 3, "q3": "blue"}},
                    headers=auth(b))
    assert r.status_code == 404


def test_free_text_report_and_reactions(client, db, make_user):
    owner, member, sid = _poll(client, db, make_user)
    r = client.post(f"/v1/surveys/{sid}/report", json={"reason": "this is not a real question"}, headers=auth(member))
    assert r.status_code == 200, r.text
    client.post(f"/v1/surveys/{sid}/reaction", json={"value": "like"}, headers=auth(member))
    got = client.get(f"/v1/surveys/{sid}/reaction", headers=auth(member)).json()
    assert got == {"survey_id": sid, "likes": 1, "dislikes": 0, "mine": "like"}
    cid = client.post(f"/v1/surveys/{sid}/comments", json={"text": "Why ask?"}, headers=auth(member)).json()["id"]
    r = client.post(f"/v1/surveys/comments/{cid}/report", json={"reason": "rude to me"}, headers=auth(owner))
    assert r.status_code == 200, r.text
    assert client.delete(f"/v1/surveys/comments/{cid}", headers=auth(make_user())).status_code == 404


def test_csv_cells_cannot_start_a_formula():
    for bad in ("=1+1", "  =1+1", "+1", "-1", "@x", "\t=1", "\n=1", "|calc"):
        assert results.safe_cell(bad).startswith("'"), bad
    assert results.safe_cell(-5) == -5 and results.safe_cell("fine") == "fine"


# ---------- money ----------

def _ledger(db):
    from agora.modules.payments.models import LedgerTransaction
    return db.execute(select(LedgerTransaction)).scalars().all()


def _balance(db, user_id):
    from agora.modules.payments import api as pay
    return pay.get_or_create_wallet(db, "user", user_id, "CAD")["balance_minor"]


def _ad_in_review(client, db, make_user):
    owner = _old(make_user, "owner")
    sid = _draft(client, owner, sponsored=True, sponsor_name="Notebook Co.")
    _fund(db, owner.id)
    assert client.post(f"/v1/surveys/{sid}/publish", headers=auth(owner)).json()["status"] == "in_review"
    assert client.post(f"/v1/surveys/{sid}/publish", headers=auth(owner)).status_code == 409
    assert _balance(db, owner.id) == 0
    return owner, sid


@pytest.mark.parametrize("how", ["close", "delete"])
def test_ad_withdrawn_before_review_is_refunded_once(client, db, make_user, how):
    owner, sid = _ad_in_review(client, db, make_user)
    if how == "close":
        assert client.post(f"/v1/surveys/{sid}/close", headers=auth(owner)).status_code == 200
        assert client.post(f"/v1/surveys/{sid}/close", headers=auth(owner)).status_code == 409
        mod = make_user("mod")
        r = client.post(f"/v1/surveys/{sid}/review", json={"decision": "approve"}, headers=auth(mod, "moderator"))
        assert r.status_code == 409  # a withdrawn ad can never go live
        assert client.get("/v1/surveys/review/queue", headers=auth(mod, "moderator")).json() == []
    assert client.delete(f"/v1/surveys/{sid}", headers=auth(owner)).status_code == 204
    db.expire_all()
    assert _balance(db, owner.id) == 500


def test_account_deletion_refunds_a_waiting_ad(client, db, make_user):
    owner, _ = _ad_in_review(client, db, make_user)
    api.delete_user_data(db, owner.id)
    db.commit()
    assert _balance(db, owner.id) == 500


def test_moderator_cannot_review_their_own_ad(client, db, make_user):
    owner, sid = _ad_in_review(client, db, make_user)
    r = client.post(f"/v1/surveys/{sid}/review", json={"decision": "approve"}, headers=auth(owner, "moderator"))
    assert r.status_code == 403


def test_free_poll_needs_no_payments_and_pricing_says_billing_is_off(client, db, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_FEATURES_ENABLED", "surveys")
    release.reload()
    try:
        owner, _, sid = _poll(client, db, make_user)
        assert _get(client, owner, sid)["status"] == "live"
        assert client.get("/v1/surveys/pricing", headers=auth(owner)).json()["paid_available"] is False
        assert _ledger(db) == []
    finally:
        monkeypatch.undo()
        release.reload()
    assert client.get("/v1/surveys/pricing", headers=auth(owner)).json()["paid_available"] is True


def test_minor_may_run_a_group_poll_but_not_post_across_agora(client, db, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_MIN_AGE", "13")
    teen = make_user("teen", adult_confirmed=False, age_checked=True)
    gid = cg.create_group(db, "Lab", teen.id).id
    db.commit()
    sid = client.post("/v1/surveys", json={"audience": "group", "group_id": gid, "title": "Lunch?",
                                           "questions": POLL_Q}, headers=auth(teen)).json()["id"]
    assert client.post(f"/v1/surveys/{sid}/publish", headers=auth(teen)).status_code == 200
    wide = _draft(client, teen)
    assert client.post(f"/v1/surveys/{wide}/publish", headers=auth(teen)).status_code == 403

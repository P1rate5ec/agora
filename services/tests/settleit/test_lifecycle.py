"""Every state and who may move it: hidden claims, signatures, withdrawal, silence, runners, results, erasure."""
from datetime import timedelta

import pytest

from agora.core import events
from agora.core.ids import utcnow
from agora.modules.settleit import api as si_api
from agora.modules.settleit.models import SIClaim, SIDispute, SIResult
from tests.conftest import auth
from tests.settleit.test_settleit import TEST, sealed, start

BASE = "/v1/settleit/disputes"
CLAIM = {"claim": "secret claim", "would_change_mind": "secret gap", "prediction": "secret prediction"}


@pytest.fixture
def trio(make_user):
    return make_user("Ann"), make_user("Ben"), make_user("Lab")


def invite(client, a, b, topic="Is the effect real"):
    r = client.post(BASE, json={"other_user_id": b.id, "topic": topic}, headers=auth(a))
    assert r.status_code == 201, r.text
    return r.json()["id"]


def see(client, did, u):
    r = client.get(f"{BASE}/{did}", headers=auth(u))
    assert r.status_code == 200, r.text
    return r.json()


def post(client, did, path, u, body=None):
    return client.post(f"{BASE}/{did}/{path}", json=body or {}, headers=auth(u))


def running(client, a, b, runner):
    did = sealed(client, a, b)
    assert post(client, did, "lab", a, {"lab_user_id": runner.id}).status_code == 200
    r = post(client, did, "lab/approve", b)
    assert r.status_code == 200, r.text
    if runner.id not in (a.id, b.id):
        assert post(client, did, "lab/answer", runner, {"accept": True}).status_code == 200
    return did


def test_claims_stay_hidden_until_both_are_in(client, trio):
    a, b, _ = trio
    did = invite(client, a, b)
    post(client, did, "respond", b, {"accept": True})
    assert client.put(f"{BASE}/{did}/claim", json=CLAIM, headers=auth(a)).status_code == 200
    seen = see(client, did, b)
    assert "secret" not in str(seen) and seen["page"]["claims_and_predictions"]["A"]["hidden"]
    assert seen["page"]["claims_and_predictions"]["A"]["submitted"] and seen["turn"] == "you"
    assert see(client, did, a)["page"]["claims_and_predictions"]["A"]["claim"] == "secret claim"
    assert see(client, did, a)["turn"] == "other"
    # withdrawing before both are in never reveals it
    post(client, did, "withdraw", b)
    assert "secret" not in str(see(client, did, b))


def test_turns_and_actions_through_the_whole_flow(client, trio):
    a, b, lab = trio
    did = invite(client, a, b)
    assert see(client, did, a)["actions"] == ["withdraw"] and see(client, did, a)["turn"] == "other"
    assert see(client, did, b)["actions"] == ["decline", "accept"] and see(client, did, b)["turn"] == "you"
    assert post(client, did, "respond", a, {"accept": True}).status_code == 403
    assert post(client, did, "withdraw", b).status_code == 409
    post(client, did, "respond", b, {"accept": True})
    assert post(client, did, "respond", b, {"accept": False}).status_code == 409
    for u in (a, b):
        client.put(f"{BASE}/{did}/claim", json=CLAIM, headers=auth(u))
    assert "propose_test" in see(client, did, a)["actions"] and see(client, did, a)["turn"] == "either"
    post(client, did, "tests", a, TEST)
    assert "sign" in see(client, did, b)["actions"]
    post(client, did, "sign", a, {"version": 1})
    assert see(client, did, a)["turn"] == "other" and "unsign" in see(client, did, a)["actions"]
    assert client.delete(f"{BASE}/{did}/sign", headers=auth(a)).status_code == 200
    assert see(client, did, a)["page"]["proposed_test"]["signed_by"] == []
    for u in (a, b):
        post(client, did, "sign", u, {"version": 1})
    assert post(client, did, "sign", b, {"version": 1}).json()["status"] == "sealed"  # repeated click
    assert client.delete(f"{BASE}/{did}/sign", headers=auth(a)).status_code == 409
    assert client.put(f"{BASE}/{did}/claim", json=CLAIM, headers=auth(a)).status_code == 409
    assert see(client, did, a)["turn"] == "either" and "choose_runner" in see(client, did, a)["actions"]
    post(client, did, "lab", a, {"lab_user_id": lab.id})
    assert "approve_runner" in see(client, did, b)["actions"] and see(client, did, b)["turn"] == "you"
    assert client.get(f"{BASE}/{did}", headers=auth(lab)).status_code == 404
    assert client.get(BASE, headers=auth(lab)).json() == []  # not even the topic before both approve
    post(client, did, "lab/approve", b)
    assert see(client, did, lab)["actions"] == ["decline_run", "accept_run"]
    assert see(client, did, a)["turn"] == "runner"
    post(client, did, "lab/answer", lab, {"accept": True})
    assert see(client, did, lab)["actions"] == ["submit_result", "step_down"]
    assert see(client, did, a)["actions"] == ["request_stop"]
    post(client, did, "result", lab, {"outcome": "a_supported", "observations": "A was higher"})
    assert see(client, did, a)["turn"] == "you" and "acknowledge" in see(client, did, b)["actions"]


def test_invitation_refusals_say_nothing_about_why(client, trio, make_user, monkeypatch):
    a, b, _ = trio
    minor = make_user("Kid", adult_confirmed=False, age_checked=True)
    bot = make_user("Bot", is_agent=True)
    from agora.modules.moderation import api as mod

    monkeypatch.setattr(mod, "is_blocked", lambda db, x, y: {x, y} == {a.id, b.id})
    details = set()
    for target in (minor.id, bot.id, b.id, "nobody"):
        r = client.post(BASE, json={"other_user_id": target, "topic": "topic here"}, headers=auth(a))
        details.add((r.status_code, r.json()["detail"]))
    assert details == {(400, "you cannot invite that person")}
    assert client.post(BASE, json={"other_user_id": a.id, "topic": "topic here"}, headers=auth(a)).status_code == 400


def test_duplicate_and_flood_invitations(client, trio):
    a, b, _ = trio
    invite(client, a, b)
    assert client.post(BASE, json={"other_user_id": b.id, "topic": "Is the effect real"}, headers=auth(a)).status_code == 409
    codes = [client.post(BASE, json={"other_user_id": b.id, "topic": f"topic {i}"}, headers=auth(a)).status_code
             for i in range(12)]
    assert codes.count(201) == 2 and codes[-1] == 409  # three open with one person at most


@pytest.mark.parametrize("stage", ["invited", "negotiating", "sealed", "lab_pending"])
def test_withdraw_before_the_run(client, trio, stage):
    a, b, lab = trio
    if stage == "invited":
        did = invite(client, a, b)
    elif stage == "negotiating":
        did = start(client, a, b)
    else:
        did = sealed(client, a, b)
        if stage == "lab_pending":
            post(client, did, "lab", a, {"lab_user_id": lab.id})
            post(client, did, "lab/approve", b)
    assert post(client, did, "withdraw", a).json()["status"] == "withdrawn"
    assert post(client, did, "withdraw", a).status_code == 409
    assert see(client, did, b)["actions"] == [] and see(client, did, b)["turn"] == "none"
    assert client.get(f"{BASE}/{did}", headers=auth(lab)).status_code == 404


def test_stopping_a_running_test_needs_both(client, trio):
    a, b, lab = trio
    did = running(client, a, b, lab)
    assert post(client, did, "withdraw", a).json()["status"] == "running"
    assert post(client, did, "withdraw", a).status_code == 409
    assert see(client, did, b)["actions"] == ["agree_stop", "keep_running"]
    assert post(client, did, "keep-running", b).json()["cancel_requested_by"] is None
    assert post(client, did, "keep-running", b).status_code == 409
    post(client, did, "withdraw", a)
    assert post(client, did, "withdraw", b).json()["status"] == "withdrawn"
    assert post(client, did, "result", lab, {"outcome": "a_supported", "observations": "x"}).status_code == 404


def test_overdue_run_can_be_dropped_or_runner_released(client, trio, db):
    a, b, lab = trio
    did = running(client, a, b, lab)
    assert post(client, did, "lab/reject", a).status_code == 409
    db.get(SIDispute, did).deadline_at = utcnow() - timedelta(days=1)
    db.commit()
    assert si_api.expire_due(db) == 0  # a running test is never dropped by itself
    assert "reject_runner" in see(client, did, a)["actions"]
    assert post(client, did, "lab/reject", a).json()["status"] == "sealed"
    assert client.get(f"{BASE}/{did}", headers=auth(lab)).status_code == 404


def test_silence_lapses(client, trio, db):
    a, b, lab = trio
    inv = invite(client, a, b)
    pend = sealed(client, a, b)
    post(client, pend, "lab", a, {"lab_user_id": lab.id})
    post(client, pend, "lab/approve", b)
    assert si_api.expire_due(db) == 0
    db.commit()
    for did in (inv, pend):
        db.get(SIDispute, did).deadline_at = utcnow() - timedelta(seconds=1)
    db.commit()
    assert post(client, inv, "respond", b, {"accept": True}).status_code == 409
    assert see(client, inv, a)["status"] == "expired"
    assert si_api.expire_due(db) >= 1
    db.commit()
    assert see(client, pend, a)["status"] == "sealed" and see(client, pend, a)["lab_user_id"] is None
    assert post(client, pend, "lab/answer", lab, {"accept": True}).status_code == 404


def test_one_of_the_two_runs_it(client, trio):
    a, b, _ = trio
    did = sealed(client, a, b)
    assert post(client, did, "lab", a, {"lab_user_id": a.id, "amount_minor": 100}).status_code == 400
    assert post(client, did, "lab", a, {"lab_user_id": a.id}).status_code == 200
    r = post(client, did, "lab/approve", b)
    assert r.json()["status"] == "running" and r.json()["runner_is"] == "A"
    assert see(client, did, a)["actions"] == ["submit_result", "request_stop"]
    assert post(client, did, "result", b, {"outcome": "a_supported", "observations": "x"}).status_code == 404
    post(client, did, "result", a, {"outcome": "a_supported", "observations": "I ran it"})
    res = see(client, did, b)["page"]["result"]
    assert res["standing"] == "waiting" and list(res["answers"]) == ["A"]  # running it counts as A's yes
    assert post(client, did, "result/answer", b, {"verdict": "contested"}).status_code == 400
    r = post(client, did, "result/answer", b, {"verdict": "contested", "reason": "the blank was skipped"})
    assert r.status_code == 200 and see(client, did, a)["page"]["result"]["standing"] == "contested"
    post(client, did, "result/answer", b, {"verdict": "acknowledged"})
    assert see(client, did, a)["page"]["result"]["standing"] == "acknowledged"


def test_third_party_result_needs_evidence_and_both_answers(client, trio, db, make_user):
    a, b, lab = trio
    did = running(client, a, b, lab)
    assert post(client, did, "result", lab, {"outcome": "a_supported"}).status_code == 400
    for bad in ("javascript:alert(1)", "ftp://x.test/a", "https://u:p@x.test/", "https://x.test/a b"):
        assert post(client, did, "result", lab, {"outcome": "a_supported", "evidence_url": bad}).status_code == 400
    assert post(client, did, "result", lab, {"outcome": "a_supported",
                                             "evidence_url": "https://data.example.org/run1"}).status_code == 201
    assert post(client, did, "result", lab, {"outcome": "b_supported", "observations": "again"}).status_code == 404
    assert post(client, did, "result/answer", lab, {"verdict": "acknowledged"}).status_code == 403
    assert post(client, did, "result/answer", make_user("Out"), {"verdict": "acknowledged"}).status_code == 404
    post(client, did, "result/answer", a, {"verdict": "acknowledged"})
    row = db.query(SIResult).one()
    row.answer_by = utcnow() - timedelta(days=1)
    db.commit()
    assert see(client, did, b)["page"]["result"]["standing"] == "no_answer"  # silence is not agreement
    assert post(client, did, "result/answer", b, {"verdict": "acknowledged"}).status_code == 409


def test_runner_can_step_down_and_conflict_appearing_later_blocks_acceptance(client, trio, db, make_user):
    from agora.core import groups

    a, b, lab = trio
    did = running(client, a, b, lab)
    assert post(client, did, "lab/step-down", a).status_code == 404
    assert post(client, did, "lab/step-down", lab).status_code == 200
    assert see(client, did, a)["status"] == "sealed" and see(client, did, a)["lab_user_id"] is None
    post(client, did, "lab", a, {"lab_user_id": lab.id})
    post(client, did, "lab/approve", b)
    groups.create_group(db, "New", b.id, [lab.id])
    db.commit()
    assert post(client, did, "lab/answer", lab, {"accept": True}).status_code == 409
    assert client.post(f"{BASE}/{did}/lab/answer", json={"accept": False}, headers=auth(lab)).status_code == 200


def test_minor_and_agent_cannot_run_it(client, trio, make_user):
    a, b, _ = trio
    did = sealed(client, a, b)
    for u in (make_user("Kid", adult_confirmed=False, age_checked=True), make_user("Bot", is_agent=True)):
        r = post(client, did, "lab", a, {"lab_user_id": u.id})
        assert r.status_code == 409 and r.json()["detail"] == "that person cannot run a test"


def test_block_between_the_two_freezes_everything_but_withdrawal(client, trio, monkeypatch):
    a, b, _ = trio
    did = start(client, a, b)
    post(client, did, "tests", a, TEST)
    from agora.modules.moderation import api as mod

    monkeypatch.setattr(mod, "is_blocked", lambda db, x, y: {x, y} == {a.id, b.id})
    assert post(client, did, "sign", b, {"version": 1}).status_code == 403
    assert post(client, did, "tests", b, TEST).status_code == 403
    assert client.put(f"{BASE}/{did}/claim", json=CLAIM, headers=auth(a)).status_code == 403
    assert see(client, did, a)["actions"] == ["withdraw"]
    assert post(client, did, "withdraw", b).json()["status"] == "withdrawn"


def test_agents_can_do_nothing_and_paid_needs_escrow(client, trio, make_user, monkeypatch):
    a, b, lab = trio
    did = sealed(client, a, b)
    bot = make_user("Bot", is_agent=True, owner_user_id=a.id)
    for method, path in (("post", "lab"), ("post", "lab/approve"), ("post", "withdraw"), ("put", "claim"),
                         ("post", "result"), ("post", "responses"), ("put", "publish"), ("post", "result/answer")):
        assert client.request(method, f"{BASE}/{did}/{path}", json={}, headers=auth(bot)).status_code in (403, 422)
    from agora.core import release

    monkeypatch.setattr(release, "is_running", lambda name: name != "escrow")
    r = post(client, did, "lab", a, {"lab_user_id": lab.id, "amount_minor": 500})
    assert r.status_code == 400 and "not available" in r.json()["detail"]
    assert see(client, did, a)["page"]["paid_available"] is False


def test_fee_terms_are_shown_and_cannot_silently_change(client, trio):
    a, b, lab = trio
    did = sealed(client, a, b)
    r = post(client, did, "lab", a, {"lab_user_id": lab.id, "amount_minor": 5000, "currency": "cad"})
    assert r.json()["fee"] == {"amount_minor": 5000, "currency": "CAD"}
    assert post(client, did, "lab", b, {"lab_user_id": lab.id, "amount_minor": 1}).status_code == 409
    assert post(client, did, "lab", b, {"lab_user_id": lab.id, "amount_minor": 100_000_000}).status_code == 400


def test_publication_needs_both_and_lapses_when_the_record_changes(client, trio, monkeypatch, make_user):
    a, b, lab = trio
    monkeypatch.setenv("AGORA_FLAG_SETTLEIT_PUBLISH", "1")
    did = running(client, a, b, lab)
    post(client, did, "result", lab, {"outcome": "a_supported", "observations": "clear"})
    reader = make_user("Reader")

    def consent(u, on=True):
        return client.put(f"{BASE}/{did}/publish", json={"publish": on}, headers=auth(u))

    public = f"/v1/settleit/public/{did}"
    consent(a)
    assert client.get(public, headers=auth(reader)).status_code == 404
    consent(b)
    body = client.get(public, headers=auth(reader)).json()
    assert body["claims_and_predictions"]["A"]["name"] == "Party A" and "neutral_lab" not in body
    post(client, did, "responses", a, {"text": "One caveat."})
    assert client.get(public, headers=auth(reader)).status_code == 404  # agreed to the old record only
    consent(a)
    consent(b)
    assert client.get(public, headers=auth(reader)).status_code == 200
    consent(b, False)
    assert client.get(public, headers=auth(reader)).status_code == 404
    consent(b)
    monkeypatch.delenv("AGORA_FLAG_SETTLEIT_PUBLISH")
    assert client.get(public, headers=auth(reader)).status_code == 404


def test_both_accounts_deleted(client, trio, db):
    a, b, _ = trio
    did = start(client, a, b)
    post(client, did, "tests", a, TEST)
    for u in (a, b):
        events.publish(db, "user.deleted", {"user_id": u.id})
        db.commit()
    rows = db.query(SIClaim).filter_by(dispute_id=did).all()
    assert {r.user_id for r in rows} == {"deleted:a", "deleted:b"} and all(not r.claim for r in rows)
    d = db.get(SIDispute, did)
    db.refresh(d)
    assert (d.status, d.topic, d.party_a_id, d.party_b_id) == ("cancelled", "(removed)", "deleted:a", "deleted:b")


def test_runner_deleted_returns_to_choosing(client, trio, db):
    a, b, lab = trio
    did = running(client, a, b, lab)
    events.publish(db, "user.deleted", {"user_id": lab.id})
    db.commit()
    seen = see(client, did, a)
    assert seen["status"] == "sealed" and seen["lab_user_id"] is None


def test_deleting_a_party_keeps_the_resulted_record_and_export_is_complete(client, trio, db):
    a, b, _ = trio
    did = running(client, a, b, a)
    post(client, did, "result", a, {"outcome": "a_supported", "observations": "seen"})
    post(client, did, "result/answer", b, {"verdict": "contested", "reason": "not blind"})
    mine = si_api.export_user_data(db, a.id)
    assert mine["tests_proposed"] and mine["results_recorded"] and mine["result_answers"]
    assert si_api.export_user_data(db, b.id)["result_answers"][0]["reason"] == "not blind"
    events.publish(db, "user.deleted", {"user_id": b.id})
    db.commit()
    seen = see(client, did, a)
    assert seen["status"] == "resulted" and seen["names"]["B"] == "Deleted account"
    assert "not blind" not in str(seen) and seen["page"]["claims_and_predictions"]["B"]["claim"] == ""


def test_lists_are_paged_and_outsiders_get_404(client, trio, make_user):
    a, b, _ = trio
    ids = [invite(client, a, b, f"topic {i}") for i in range(3)]
    assert len(client.get(f"{BASE}?limit=2", headers=auth(a)).json()) == 2
    assert len(client.get(f"{BASE}?limit=2&offset=2", headers=auth(a)).json()) == 1
    assert client.get(f"{BASE}?limit=1000", headers=auth(a)).status_code == 422
    out = make_user("Out")
    for method, path in (("get", ""), ("get", "/lab-candidates"), ("post", "/withdraw"), ("post", "/lab/approve")):
        assert client.request(method, f"{BASE}/{ids[0]}{path}", headers=auth(out)).status_code == 404


def _hired(client, db, a, b, lab):
    from agora.modules.settleit.models import SIDispute

    did = sealed(client, a, b)
    post(client, did, "lab", a, {"lab_user_id": lab.id, "amount_minor": 5000, "currency": "cad"})
    post(client, did, "lab/approve", b)
    assert post(client, did, "lab/answer", lab, {"accept": True}).status_code == 200
    db.expire_all()
    deal_id = db.get(SIDispute, did).escrow_deal_id
    assert deal_id, db.get(SIDispute, did).escrow_note
    return did, deal_id


def _deal_state(db, deal_id):
    from agora.modules.escrow import api as escrow

    db.expire_all()
    return escrow.deal_status(db, deal_id)["state"]


def test_calling_the_test_off_cancels_its_unpaid_deal(client, trio, db):
    a, b, lab = trio
    did, deal_id = _hired(client, db, a, b, lab)
    post(client, did, "withdraw", a)
    assert post(client, did, "withdraw", b).json()["status"] == "withdrawn"
    assert _deal_state(db, deal_id) == "cancelled"


def test_a_runner_who_steps_down_leaves_no_deal_behind(client, trio, db):
    a, b, lab = trio
    did, deal_id = _hired(client, db, a, b, lab)
    assert post(client, did, "lab/step-down", lab).status_code == 200
    assert _deal_state(db, deal_id) == "cancelled" and see(client, did, a)["escrow_deal_id"] is None


def test_a_paid_runner_deal_is_not_cancelled_behind_their_back(client, trio, db):
    from agora.modules.escrow import service as escrow

    a, b, lab = trio
    did, deal_id = _hired(client, db, a, b, lab)
    escrow.propose(db, deal_id, a.id)
    escrow.sign(db, deal_id, a.id)
    escrow.sign(db, deal_id, lab.id)
    escrow.mark_funded(db, escrow.get_deal(db, deal_id), "card")
    db.commit()
    post(client, did, "withdraw", a)
    post(client, did, "withdraw", b)
    assert _deal_state(db, deal_id) == "funded" and "already paid" in see(client, did, a)["escrow_note"]

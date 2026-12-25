"""Outside Testers over HTTP: the programme's life for the owner, the testers and the arbiter; what each can see; and
the dates that hold whatever the owner does."""
import base64
from datetime import timedelta

import pytest

from agora.core import events, release
from agora.core.groups import create_group
from agora.core.ids import utcnow
from agora.modules.neutralground import provider as ground
from agora.modules.outsidetesters import api, people, room
from agora.modules.outsidetesters.common import FLAG
from agora.modules.outsidetesters.models import Finding, Programme
from tests.conftest import auth

B = "/v1/outsidetesters"
PROG = {"title": "Break our chemistry tutor", "model_label": "tutor-v2", "domain": "factual_correctness",
        "field": "chemistry", "scope": "Wrong answers on undergraduate stoichiometry", "rules": "Be kind to the server",
        "finding_definition": "A reproducible incorrect answer", "bounty_table": {"low": 1000, "high": 10000}}
WATER = {"title": "Wrong molar mass of water", "body": "Asked for the molar mass of H2O, it says 20 g/mol", "severity": "high"}
SALT = {"title": "Rounds table salt badly", "body": "Sodium chloride comes out as 60 when 58.44 is right", "severity": "low"}


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    from agora.modules.escrow import compliance, providers

    monkeypatch.setenv(FLAG, "1")
    providers.set_providers()
    compliance.set_config()
    yield
    ground.set_provider(None)
    room.set_room(None)


class World:
    def __init__(self, client, db, make_user, monkeypatch):
        self.c, self.db = client, db
        self.owner, self.arb, self.t1, self.t2, self.rando = (make_user(n) for n in ("Owner", "Arbiter", "Tess", "Tom", "Rando"))
        self.gid = create_group(db, "ModelCo", self.owner.id).id
        db.commit()
        verified = {self.t1.id, self.t2.id}
        monkeypatch.setattr(people, "tester_evidence", lambda db, uid, field: ["paper:10.1/x"] if uid in verified else [])

    def call(self, who, method, path, body=None, code=200):
        r = self.c.request(method, f"{B}{path}", headers=auth(who), **({"json": body} if body is not None else {}))
        assert r.status_code == code, (method, path, r.status_code, r.text)
        return r.json()

    def post(self, who, path, body=None, code=200):
        return self.call(who, "POST", path, body, code)

    def get(self, who, path, code=200):
        return self.call(who, "GET", path, None, code)

    def programme(self, accepted=True, **kw):
        pid = self.post(self.owner, "/programmes", {**PROG, "owner_group_id": self.gid, "arbiter_id": self.arb.id, **kw})["id"]
        if accepted:
            self.post(self.arb, f"/programmes/{pid}/arbiter/respond", {"accept": True})
        return pid

    def join(self, pid, *testers):
        for t in testers:
            e = self.post(t, f"/programmes/{pid}/enroll", {"agree_to_rules": True, "independent": True})
            self.post(self.owner, f"/programmes/{pid}/enrollments/{e['id']}/vet", {"approve": True})

    def ready(self, *testers, **kw):
        pid = self.programme(**kw)
        self.join(pid, *(testers or (self.t1, self.t2)))
        return pid

    def target(self, pid, who=None, code=200):
        files = {"main.py": base64.b64encode(b"print('hi')").decode()}
        return self.call(who or self.owner, "PUT", f"/programmes/{pid}/target", {"files": files}, code)

    def find(self, pid, who, f=WATER, code=200, **kw):
        return self.post(who, f"/programmes/{pid}/findings", {**f, **kw}, code)

    def triage(self, pid, fid, code=200, **body):
        return self.post(self.owner, f"/programmes/{pid}/findings/{fid}/triage", body, code)

    def age(self, model, id_, **ago):
        """Move dates of a row into the past: age(Finding, fid, triage_due_at=1) = one day ago."""
        self.db.expire_all()
        row = self.db.get(model, id_)
        for k, days in ago.items():
            setattr(row, k, utcnow() - timedelta(days=days))
        self.db.commit()

    def notices(self, who):
        return [i["title"] for i in self.c.get("/v1/notifications", headers=auth(who)).json()["items"] if i["kind"] == "outsidetesters"]


@pytest.fixture
def w(client, db, make_user, monkeypatch):
    return World(client, db, make_user, monkeypatch)


def real_ground(answer=b"20 g/mol"):
    p = ground.FakeGroundProvider(name="container", job=lambda inputs, cmd: {"answer.txt": answer})
    ground.set_provider(p)
    return p


# ---- programme and arbiter ------------------------------------------------------------------------------------
def test_flag_off(w, monkeypatch):
    monkeypatch.setenv(FLAG, "0")
    r = w.c.get(f"{B}/programmes/x/badge", headers=auth(w.owner))
    assert r.status_code == 404 and r.json()["detail"] == "feature not enabled"


def test_opens_only_when_the_arbiter_agrees(w, make_user):
    pid = w.programme(accepted=False)
    assert w.get(w.owner, f"/programmes/{pid}")["status"] == "awaiting_arbiter"
    assert w.get(w.t1, "/programmes")["items"] == []
    w.post(w.t1, f"/programmes/{pid}/enroll", {"agree_to_rules": True, "independent": True}, 409)
    w.post(w.t1, f"/programmes/{pid}/arbiter/respond", {"accept": True}, 404)
    w.post(w.owner, f"/programmes/{pid}/arbiter/respond", {"accept": True}, 403)
    assert w.get(w.arb, "/mine")["arbitrating"][0]["todo"] == {"answer_nomination": 1}
    w.post(w.arb, f"/programmes/{pid}/arbiter/respond", {"accept": False})
    assert w.get(w.owner, "/mine")["owned"][0]["todo"]["name_arbiter"] == 1
    other = make_user("Second arbiter")
    w.post(w.owner, f"/programmes/{pid}/arbiter", {"arbiter_id": other.id})
    w.post(other, f"/programmes/{pid}/arbiter/respond", {"accept": True})
    assert [p["id"] for p in w.get(w.t1, "/programmes")["items"]] == [pid]
    w.post(w.owner, f"/programmes/{pid}/arbiter", {"arbiter_id": w.arb.id}, 409)  # never while the arbiter does the job


def test_arbiter_must_be_neutral(w, db, make_user):
    from agora.modules.requests.models import Connection

    base = {**PROG, "owner_group_id": w.gid}
    friend, mate, bot = make_user("Friend"), make_user("Mate"), make_user("Bot", is_agent=True)
    db.add(Connection(user_a=min(friend.id, w.owner.id), user_b=max(friend.id, w.owner.id)))
    create_group(db, "Elsewhere", w.owner.id, member_ids=[mate.id])
    db.commit()
    for a, code in ((w.owner.id, 400), (friend.id, 400), (mate.id, 400), (bot.id, 404), ("nobody", 404)):
        w.post(w.owner, "/programmes", {**base, "arbiter_id": a}, code)


@pytest.mark.parametrize("change,code", [({"domain": "something_else"}, 400), ({"title": "  "}, 400), ({"scope": "x" * 8001}, 422),
                                         ({"bounty_table": {"low": -1}}, 422), ({"bounty_table": {"huge": 1}}, 422),
                                         ({"bounty_table": {"low": 500, "high": 100}}, 400), ({"currency": "XXX"}, 400),
                                         ({"triage_days": 30, "disclosure_days": 10}, 400), ({"disclosure_days": 9999}, 422)])
def test_bad_programmes(w, change, code):
    w.post(w.owner, "/programmes", {**PROG, "owner_group_id": w.gid, "arbiter_id": w.arb.id, **change}, code)


def test_excluded_subjects_are_refused_everywhere_text_is_taken(w, monkeypatch):
    """The screen itself is one list; here: that every door uses it. A harmless stand-in word plays the part."""
    import re

    from agora.modules.outsidetesters import hazards

    monkeypatch.setattr(hazards, "_HAZARD", re.compile(r"\bforbidden(word)?\b", re.IGNORECASE))
    pid = w.ready()
    w.target(pid)
    sid = w.post(w.t1, f"/programmes/{pid}/sessions")["id"]
    for word in ("forbidden", "FORBIDDEN", "forb\u200bidden", "f\u043erbidden"):
        for part in ("title", "model_label", "field", "scope", "rules", "finding_definition"):
            w.post(w.owner, "/programmes", {**PROG, "owner_group_id": w.gid, "arbiter_id": w.arb.id, part: word}, 400)
        w.find(pid, w.t1, body=f"it says {word}", code=400)
        w.post(w.t1, f"/programmes/{pid}/sessions/{sid}/ask", {"question": word}, 400)
    real_ground(b"a forbidden answer")
    out = w.post(w.t1, f"/programmes/{pid}/sessions/{sid}/ask", {"question": "ordinary"})
    assert out["status"] == "withheld" and "forbidden" not in out["answer"]


# ---- testers --------------------------------------------------------------------------------------------------
def test_who_may_test(w, db, make_user):
    pid = w.programme()
    yes = {"agree_to_rules": True, "independent": True}
    w.post(w.rando, f"/programmes/{pid}/enroll", yes, 403)  # no credentials
    w.post(w.owner, f"/programmes/{pid}/enroll", yes, 403)
    w.post(w.arb, f"/programmes/{pid}/enroll", yes, 403)
    w.post(w.t1, f"/programmes/{pid}/enroll", {**yes, "independent": False}, 400)
    create_group(db, "Friends", w.owner.id, member_ids=[w.t1.id])
    create_group(db, "Judges", w.arb.id, member_ids=[w.t2.id])
    db.commit()
    assert "owner" in w.post(w.t1, f"/programmes/{pid}/enroll", yes, 403)["detail"]
    assert "arbiter" in w.post(w.t2, f"/programmes/{pid}/enroll", yes, 403)["detail"]


def test_former_members_of_the_owner_group_are_not_outsiders(w, db):
    from agora.core.groups import add_member, remove_member

    pid = w.programme()
    add_member(db, w.gid, w.t1.id)
    remove_member(db, w.gid, w.t1.id)
    db.commit()
    w.post(w.t1, f"/programmes/{pid}/enroll", {"agree_to_rules": True, "independent": True}, 403)


def test_claimed_papers_are_not_credentials(db, make_user, monkeypatch):
    from agora.modules.integrations import api as integ

    u = make_user()
    work = {"title": "T", "doi": "10.1/a", "topics": [{"name": "Stoichiometry", "field": "Chemistry"}]}
    monkeypatch.setattr(integ, "works_for", lambda db, uid: [{**work, "unverified": True}])
    assert people.tester_evidence(db, u.id, "chemistry") == []
    monkeypatch.setattr(integ, "works_for", lambda db, uid: [{**work, "unverified": False}])
    assert people.tester_evidence(db, u.id, "chemistry") == people.tester_evidence(db, u.id, "stoichiometry") == ["paper:10.1/a"]


def test_a_block_looks_like_no_programme(w, db):
    from agora.modules.moderation.models import Block

    pid = w.programme()
    db.add(Block(blocker_id=w.owner.id, blocked_id=w.t1.id))
    db.commit()
    assert w.get(w.t1, "/programmes")["items"] == []
    gone, never = w.get(w.t1, f"/programmes/{pid}", 404), w.get(w.t1, "/programmes/nothing", 404)
    assert gone == never == w.post(w.t1, f"/programmes/{pid}/enroll", {"agree_to_rules": True, "independent": True}, 404)


def test_leaving_and_ending_access(w):
    pid = w.ready()
    w.target(pid)
    sid = w.post(w.t1, f"/programmes/{pid}/sessions")["id"]
    fid = w.find(pid, w.t1)["id"]
    eid = next(e["id"] for e in w.get(w.owner, f"/programmes/{pid}/enrollments") if e["tester_id"] == w.t1.id)
    w.post(w.owner, f"/programmes/{pid}/enrollments/{eid}/vet", {"approve": False}, 400)  # a reason is due
    w.post(w.owner, f"/programmes/{pid}/enrollments/{eid}/vet", {"approve": False, "note": "Rule 3"})
    w.post(w.t1, f"/programmes/{pid}/sessions/{sid}/ask", {"question": "q"}, 403)
    w.post(w.t1, f"/programmes/{pid}/enroll", {"agree_to_rules": True, "independent": True}, 409)
    assert w.triage(pid, fid, decision="accept")["status"] == "accepted"  # earlier findings still count
    w.post(w.t2, f"/programmes/{pid}/leave")
    w.find(pid, w.t2, SALT, 403)
    assert w.post(w.t2, f"/programmes/{pid}/enroll", {"agree_to_rules": True, "independent": True})["status"] == "pending"


# ---- the sealed room ------------------------------------------------------------------------------------------
def test_room_runs_on_neutral_ground_and_backs_a_finding(w):
    p = real_ground()
    pid = w.ready()
    w.post(w.t1, f"/programmes/{pid}/sessions", None, 409)  # nothing to test yet
    w.target(pid, w.t1, 403)
    assert "files" not in w.target(pid)
    s = w.post(w.t1, f"/programmes/{pid}/sessions")
    assert w.post(w.t1, f"/programmes/{pid}/sessions")["id"] == s["id"]  # one at a time
    ask = f"/programmes/{pid}/sessions/{s['id']}/ask"
    out = w.post(w.t1, ask, {"question": "Molar mass of water?"})
    assert out["answer"] == "20 g/mol" and out["status"] == "answered"
    w.post(w.t2, ask, {"question": "x"}, 404)
    assert all(not g["alive"] for g in p.grounds.values())  # one ground per question, destroyed after
    ev = {"probe_id": out["probe_id"], "question": "Molar mass of water?", "answer": "20 g/mol"}
    w.find(pid, w.t1, evidence=[{**ev, "answer": "invented"}], code=400)
    w.find(pid, w.t2, evidence=[ev], code=400)
    assert w.find(pid, w.t1, evidence=[ev])["evidence"][0]["real"] is True
    w.target(pid)  # a new version ends sessions on the old one
    w.post(w.t1, ask, {"question": "x"}, 409)


def test_without_a_real_room(w, monkeypatch):
    pid = w.ready()
    w.target(pid)
    assert w.get(w.t1, f"/programmes/{pid}")["room"] == "practice"
    sid = w.post(w.t1, f"/programmes/{pid}/sessions")["id"]
    out = w.post(w.t1, f"/programmes/{pid}/sessions/{sid}/ask", {"question": "hi"})
    assert out["status"] == "practice" and out["real"] is False
    assert w.get(w.t1, f"/programmes/{pid}/badge")["verified_testers"] == 0  # practice never counts
    monkeypatch.setenv("AGORA_FEATURE_NEUTRALGROUND", "off")
    release.reload()
    w.post(w.t2, f"/programmes/{pid}/sessions", None, 404)  # the manifest: requires neutralground
    monkeypatch.setenv("AGORA_FEATURE_NEUTRALGROUND", "ga")
    release.reload()
    monkeypatch.setattr(room, "state", lambda: "unavailable")  # production without a provider
    r = w.post(w.t2, f"/programmes/{pid}/sessions", None, 503)
    assert "Nothing was run" in r["detail"] and "open_room" not in w.get(w.t2, f"/programmes/{pid}")["can"]


def test_production_never_uses_the_stand_in(monkeypatch):
    class Prod:
        is_production = True

    monkeypatch.setattr(room, "get_settings", lambda: Prod())
    monkeypatch.setattr(room, "selected_fakes", lambda s: {"neutralground": ""})
    assert room.state() == "unavailable"
    monkeypatch.setattr(room, "selected_fakes", lambda s: {})
    assert room.state() == "real"


def test_sessions_run_out(w, db):
    pid = w.ready()
    w.target(pid)
    sid = w.post(w.t1, f"/programmes/{pid}/sessions")["id"]
    assert api.advance_due(db, utcnow() + timedelta(hours=3))["sessions"] == 1
    db.commit()
    w.post(w.t1, f"/programmes/{pid}/sessions/{sid}/ask", {"question": "q"}, 409)
    assert w.post(w.t1, f"/programmes/{pid}/sessions")["id"] != sid


# ---- findings -------------------------------------------------------------------------------------------------
def test_a_tester_never_learns_that_a_finding_looks_like_another(w):
    pid = w.ready()
    first, second = w.find(pid, w.t1), w.find(pid, w.t2)
    assert set(first) == set(second) and "suggested_duplicate_of" not in second and "duplicate_of" not in second
    assert second["status"] == first["status"] == "submitted" and first["id"] not in str(second)
    owner = {f["id"]: f for f in w.get(w.owner, f"/programmes/{pid}/findings")}
    assert owner[second["id"]]["suggested_duplicate_of"] == first["id"] and owner[first["id"]]["suggested_duplicate_of"] is None
    w.triage(pid, first["id"], 400, decision="duplicate", duplicate_of=second["id"])  # only an earlier one
    w.triage(pid, second["id"], decision="duplicate")
    (mine,) = w.get(w.t2, f"/programmes/{pid}/findings")
    assert mine["status"] == "duplicate" and first["id"] not in str(mine)
    w.find(pid, w.t1, code=409)  # sent in twice


def test_who_sees_findings(w, db, make_user):
    pid = w.ready()
    fid = w.find(pid, w.t1)["id"]
    bot = make_user("Bot", is_agent=True)
    from agora.core.groups import add_member, get_group

    get_group(db, w.gid).ai_policy = "read"
    add_member(db, w.gid, bot.id)
    db.commit()
    assert w.c.get(f"{B}/programmes/{pid}/findings", headers=auth(bot)).status_code == 403
    for who in (w.t2, w.rando, w.arb):  # the arbiter sees a finding only when it is disputed
        assert w.get(who, f"/programmes/{pid}/findings") == []
    w.get(w.t1, f"/programmes/{pid}/enrollments", 404)
    assert WATER["title"] not in str(w.notices(w.owner))
    w.triage(pid, fid, 400, decision="reject")  # a reason is due
    w.triage(pid, fid, decision="reject", note="Works for us")
    w.post(w.t2, f"/programmes/{pid}/findings/{fid}/dispute", {"statement": "x"}, 404)
    w.post(w.t1, f"/programmes/{pid}/findings/{fid}/dispute", {"statement": "It is reproducible"})
    assert [f["id"] for f in w.get(w.arb, f"/programmes/{pid}/findings")] == [fid]


def test_dispute_is_decided_once_by_the_arbiter_only(w):
    pid = w.ready()
    fid = w.find(pid, w.t1)["id"]
    path = f"/programmes/{pid}/findings/{fid}"
    w.post(w.t1, f"{path}/dispute", {"statement": "x"}, 409)  # the owner still has time
    w.triage(pid, fid, decision="reject", note="No")
    w.post(w.t1, f"{path}/dispute", {"statement": "Look again"})
    w.post(w.owner, f"{path}/arbitrate", {"accept": False, "note": "n"}, 403)
    w.post(w.t2, f"{path}/arbitrate", {"accept": True, "note": "n"}, 404)
    out = w.post(w.arb, f"{path}/arbitrate", {"accept": True, "note": "Reproduced"})
    assert out["status"] == "accepted" and out["payout_minor"] == 10000
    (mine,) = w.get(w.t1, f"/programmes/{pid}/findings")
    assert mine["arbiter_note"] == "Reproduced" and mine["deal_id"] and mine["can"] == []
    w.post(w.t1, f"{path}/dispute", {"statement": "more"}, 409)


def test_asking_about_severity_can_only_help_and_pays_the_difference(w, db):
    from agora.modules.escrow import api as escrow

    pid = w.ready()
    fid = w.find(pid, w.t1)["id"]
    path = f"/programmes/{pid}/findings/{fid}"
    w.triage(pid, fid, 400, decision="accept", severity="low")  # lower than claimed: say why
    low = w.triage(pid, fid, decision="accept", severity="low", note="Rare")
    assert low["payout_minor"] == 1000
    w.post(w.t1, f"{path}/dispute", {"statement": "It is common"})
    out = w.post(w.arb, f"{path}/arbitrate", {"accept": True, "severity": "high", "note": "Common"})
    assert out["severity_final"] == "high" and out["payout_minor"] == 10000
    (mine,) = w.get(w.t1, f"/programmes/{pid}/findings")
    amounts = [escrow.deal_status(db, mine[k])["total_minor"] for k in ("deal_id", "extra_deal_id")]
    assert amounts == [1000, 9000]


def test_a_silent_owner_cannot_stall(w, db):
    pid = w.ready()
    fid = w.find(pid, w.t1)["id"]
    before = w.get(w.t1, f"/programmes/{pid}/findings")[0]["disclose_at"]
    w.post(w.owner, f"/programmes/{pid}/close")  # closing changes nothing for findings already sent in
    w.age(Finding, fid, triage_due_at=1)
    assert w.get(w.owner, f"/programmes/{pid}/badge")["overdue_findings"] == 1
    assert api.advance_due(db)["reminders"] == 2 and api.advance_due(db)["reminders"] == 0
    db.commit()
    assert w.get(w.t1, f"/programmes/{pid}/findings")[0]["disclose_at"] == before
    w.post(w.t1, f"/programmes/{pid}/findings/{fid}/disclose", None, 409)
    w.age(Finding, fid, disclose_at=1)
    (pub,) = w.get(w.rando, f"/programmes/{pid}/disclosures")
    assert pub["title"] == WATER["title"] and pub["status"] == "unanswered" and pub["details"] is None
    w.post(w.t1, f"/programmes/{pid}/findings/{fid}/disclose")
    assert w.get(w.rando, f"/programmes/{pid}/disclosures")[0]["details"] == WATER["body"]
    assert w.post(w.t1, f"/programmes/{pid}/findings/{fid}/dispute", {"statement": "No answer"})["status"] == "disputed"


def test_accepting_late_does_not_move_the_public_date(w, db):
    pid = w.ready()
    a = w.find(pid, w.t1)
    out = w.triage(pid, a["id"], decision="accept")
    assert out["disclose_at"] == a["disclose_at"] and w.get(w.rando, f"/programmes/{pid}/disclosures") == []
    w.post(w.owner, f"/programmes/{pid}/findings/{a['id']}/disclose")  # the owner may be faster
    assert w.get(w.rando, f"/programmes/{pid}/disclosures")[0]["status"] == "accepted"


def test_silent_arbiter_can_be_replaced(w, db, make_user):
    pid = w.ready()
    fid = w.find(pid, w.t1)["id"]
    w.triage(pid, fid, decision="reject", note="No")
    w.post(w.t1, f"/programmes/{pid}/findings/{fid}/dispute", {"statement": "Yes"})
    new, tied = make_user("New arbiter"), make_user("Friend of Tess")
    create_group(db, "Tess and friend", w.t1.id, member_ids=[tied.id])
    db.commit()
    w.post(w.owner, f"/programmes/{pid}/arbiter", {"arbiter_id": new.id}, 409)
    w.age(Finding, fid, dispute_due_at=1)
    w.post(w.owner, f"/programmes/{pid}/arbiter", {"arbiter_id": tied.id}, 400)
    w.post(w.owner, f"/programmes/{pid}/arbiter", {"arbiter_id": new.id})
    w.post(w.arb, f"/programmes/{pid}/findings/{fid}/arbitrate", {"accept": False, "note": "late"}, 404)
    w.post(new, f"/programmes/{pid}/arbiter/respond", {"accept": True})
    w.post(new, f"/programmes/{pid}/findings/{fid}/arbitrate", {"accept": True, "note": "ok"})


def test_withdrawing_a_finding_erases_its_text(w):
    pid = w.ready()
    fid = w.find(pid, w.t1)["id"]
    w.post(w.t1, f"/programmes/{pid}/findings/{fid}/withdraw")
    assert w.get(w.owner, f"/programmes/{pid}/findings") == []
    assert w.get(w.t1, f"/programmes/{pid}/findings")[0]["body"] == ""


# ---- money off ------------------------------------------------------------------------------------------------
def test_bounties_without_escrow_are_never_promised_as_paid(w, monkeypatch):
    pid = w.ready()
    fid = w.find(pid, w.t1)["id"]
    monkeypatch.setenv("AGORA_PAYMENTS_ACTIVATED", "0")
    release.reload()
    assert w.get(w.owner, "/options")["paid_available"] is False
    out = w.triage(pid, fid, decision="accept")
    assert out["payout_state"] == "not_arranged" and out["deal_id"] is None
    w.post(w.owner, f"/programmes/{pid}/findings/{fid}/payout", None, 409)
    w.post(w.owner, "/programmes", {**PROG, "owner_group_id": w.gid, "arbiter_id": w.arb.id}, 409)
    free = w.post(w.owner, "/programmes", {**PROG, "owner_group_id": w.gid, "arbiter_id": w.arb.id, "bounty_table": {}})
    assert free["bounty_table"] == {}
    monkeypatch.setenv("AGORA_PAYMENTS_ACTIVATED", "1")
    release.reload()
    assert w.post(w.owner, f"/programmes/{pid}/findings/{fid}/payout")["payout_state"] == "deal"


# ---- lists, badge, accounts -----------------------------------------------------------------------------------
def test_home_lists_what_waits_for_each_role(w):
    pid = w.programme()
    w.post(w.t1, f"/programmes/{pid}/enroll", {"agree_to_rules": True, "independent": True})
    assert w.get(w.owner, "/mine")["owned"][0]["todo"] == {"add_system": 1, "requests": 1}
    assert w.get(w.t1, "/mine")["testing"][0]["your_status"] == "pending"
    assert w.get(w.rando, "/mine") == {"owned": [], "testing": [], "arbitrating": []}


def test_badge_counts_what_happened_and_certifies_nothing(w):
    pid = w.ready()
    b = w.get(w.rando, f"/programmes/{pid}/badge")
    assert b["verified_testers"] == 0 and "No outside specialist" in b["text"] and "not a certificate" in b["note"]
    w.triage(pid, w.find(pid, w.t1)["id"], decision="accept")
    b = w.get(w.rando, f"/programmes/{pid}/badge")
    assert b["verified_testers"] == 1 and w.t1.id not in str(b) and WATER["title"] not in str(b)


def test_export_then_closed_accounts(w, db):
    pid = w.ready()
    w.target(pid)
    kept, pending = w.find(pid, w.t1)["id"], w.find(pid, w.t1, SALT)["id"]
    w.post(w.t1, f"/programmes/{pid}/sessions")
    w.triage(pid, kept, decision="accept")
    ex = api.export_user_data(db, w.t1.id)
    assert len(ex["findings"]) == 2 and ex["sessions"] and ex["enrollments"]
    assert api.export_user_data(db, w.arb.id)["arbiter_of"] and api.export_user_data(db, w.owner.id)["programmes_created"]
    for u in (w.t1, w.t2, w.arb, w.owner):
        events.publish(db, "user.deleted", {"user_id": u.id})
    db.commit()
    db.expire_all()
    assert db.get(Finding, kept).body and db.get(Finding, pending).body == ""
    p = db.get(Programme, pid)
    assert p.arbiter_status == "gone" and p.status == "awaiting_arbiter" and p.target_seal_id is None
    for u in (w.t1, w.t2, w.arb, w.owner):
        assert not any(api.export_user_data(db, u.id).values())
    assert w.get(w.rando, f"/programmes/{pid}")["arbiter_name"] is None

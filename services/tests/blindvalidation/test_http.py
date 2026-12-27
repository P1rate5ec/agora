"""Blind Validation over HTTP: the whole life of a study for both sides, what each side can and cannot see, every way
out, deadlines, and what happens to it all when an account is closed."""
import base64
import hashlib
import hmac
import json
import os
from datetime import timedelta

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import select

from agora.core import events
from agora.core.ids import utcnow
from agora.core.models import EventLog
from agora.modules.blindvalidation import api, lifecycle, opening
from agora.modules.blindvalidation.models import BvStudy
from tests.conftest import auth

B = "/v1/blindvalidation"
SECRET = b"compound X binds target Y with Kd below 10 nM"
PROTO = b"SPR assay, 3 replicates, buffer B"
RESULT = b"Kd = 85 nM"


def b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode()


PROTO_SHA = hashlib.sha256(PROTO).hexdigest()


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    from agora.modules.escrow import compliance, providers

    monkeypatch.setenv("AGORA_FLAG_BLINDVALIDATION", "1")
    providers.set_providers()
    compliance.set_config()
    yield
    providers.set_providers()


class World:
    def __init__(self, client, db, make_user):
        self.c, self.db = client, db
        self.team, self.lab, self.other = make_user("Team Lead"), make_user("Lab Head"), make_user("Outsider")

    def post(self, who, path, body=None, code=200):
        r = self.c.post(f"{B}{path}", json=body, headers=auth(who)) if body is not None else self.c.post(f"{B}{path}", headers=auth(who))
        assert r.status_code == code, (path, r.status_code, r.text)
        return r.json()

    def get(self, who, path, code=200):
        r = self.c.get(f"{B}{path}", headers=auth(who))
        assert r.status_code == code, (path, r.status_code, r.text)
        return r.json()

    def new(self, **kw):
        return self.post(self.team, "/studies", {"title": "Binding test", "field": "biochemistry", "agree_publication": True, **kw})["id"]

    def to(self, state, sealed=None, **kw):
        sid = self.new(**kw)
        s = f"/studies/{sid}"
        steps = [
            ("prediction_sealed", lambda: self.post(self.team, f"{s}/prediction", sealed or {"payload_b64": b64(SECRET)})),
            ("lab_invited", lambda: self.post(self.team, f"{s}/lab", {"lab_id": self.lab.id})),
            ("lab_accepted", lambda: self.post(self.lab, f"{s}/lab/accept", {"agree_publication": True, "independent": True})),
            ("protocol_sealed", lambda: self.post(self.team, f"{s}/protocol", {"payload_b64": b64(PROTO)})),
            ("protocol_agreed", lambda: self.post(self.lab, f"{s}/protocol/agree", {"protocol_sha256": PROTO_SHA})),
            ("result", lambda: self.post(self.lab, f"{s}/result", {"payload_b64": b64(RESULT), "protocol_sha256": PROTO_SHA})),
        ]
        for name, step in steps:
            if state == "draft":
                break
            step()
            if name == state:
                break
        return sid

    def row(self, sid) -> BvStudy:
        self.db.expire_all()
        return self.db.get(BvStudy, sid)

    def notices(self, who):
        return [i for i in self.c.get("/v1/notifications", headers=auth(who)).json()["items"] if i["kind"] == "blindvalidation"]


@pytest.fixture
def w(client, db, make_user):
    return World(client, db, make_user)


def team_sealed(plain=SECRET):
    key, salt, iv = os.urandom(32), os.urandom(32), os.urandom(12)
    ct = iv + AESGCM(key).encrypt(iv, plain, opening.PREDICTION_AAD)
    commit = hmac.new(salt, opening.COMMIT_DOMAIN + plain, hashlib.sha256).hexdigest()
    return {"payload_b64": b64(ct), "custody": "team", "commitment": commit}, b64(key + salt)


def test_unpaid_study_from_draft_to_publication(w):
    sid = w.to("protocol_agreed")
    lab, team = w.get(w.lab, f"/studies/{sid}"), w.get(w.team, f"/studies/{sid}")
    assert lab["actions"] == ["submit_result", "withdraw"] and lab["waiting_on"] == "lab" == lab["your_role"]
    assert team["actions"] == ["set_deadline"] and lab["deal_id"] is None and "unpaid" in lab["payment_rule"]
    assert lab["result_deadline"]  # a study always has an end
    w.get(w.lab, f"/studies/{sid}/opened", 409)
    done = w.post(w.lab, f"/studies/{sid}/result", {"payload_b64": b64(RESULT), "protocol_sha256": PROTO_SHA})
    assert done["state"] == "opened" and done["payment_state"] is None and done["publish_at"]
    out = w.get(w.team, f"/studies/{sid}/opened")
    assert base64.b64decode(out["prediction_b64"]) == SECRET and base64.b64decode(out["result_b64"]) == RESULT
    # each side reads the outcome in its own words, then both publish early
    w.post(w.lab, f"/studies/{sid}/reading", {"reading": "did_not_hold", "note": "Weaker by a factor of eight."})
    w.post(w.team, f"/studies/{sid}/reading", {"reading": "unclear", "note": ""})
    w.post(w.other, f"/studies/{sid}/reading", {"reading": "held"}, 404)
    w.get(w.other, f"/public/{sid}", 404)
    assert w.post(w.team, f"/studies/{sid}/publish")["published"] is False
    assert w.post(w.lab, f"/studies/{sid}/publish")["published"] is True
    pub = w.get(w.other, f"/public/{sid}")
    assert base64.b64decode(pub["protocol_b64"]) == PROTO and pub["readings"]["lab"]["reading"] == "did_not_hold"
    assert pub["team_name"] == "Team Lead" and pub["lab_name"] == "Lab Head"
    assert not {"price_minor", "deal_id", "prediction_seal_id", "ended_note"} & set(pub)
    assert [i["id"] for i in w.get(w.other, "/public")["items"]] == [sid]


def test_lists_say_whose_turn_it_is_and_the_lab_finds_its_invitation(w):
    sid = w.to("lab_invited")
    (mine,) = w.get(w.lab, "/studies")
    assert mine["id"] == sid and mine["waiting_on"] == "lab" and mine["actions"] == ["accept", "decline"]
    assert mine["team_name"] == "Team Lead" and w.get(w.other, "/studies") == []
    (note,) = w.notices(w.lab)
    assert note["data"]["study_id"] == sid
    w.new(title="Second")
    assert [x["title"] for x in w.get(w.team, "/studies")] == ["Second", "Binding test"]  # my turn first


def test_the_lab_learns_nothing_about_the_prediction_before_its_result(w, db):
    """Not from the study, seals, lists, notices, exports, errors or stored events: two very different predictions
    look the same to the lab."""
    seen = []
    for payload in (b"yes", SECRET * 500):
        sid = w.to("protocol_agreed", {"payload_b64": b64(payload)})
        s = w.get(w.lab, f"/studies/{sid}")
        row = w.row(sid)
        assert w.c.get(f"/v1/seal/{row.prediction_seal_id}", headers=auth(w.lab)).status_code == 404
        assert w.c.get(f"/v1/seal/{row.prediction_seal_id}/payload", headers=auth(w.lab)).status_code == 404
        blob = json.dumps([s, w.get(w.lab, "/studies"), w.notices(w.lab), api.export_user_data(db, w.lab.id)])
        digest = hashlib.sha256(payload).hexdigest()
        assert digest not in blob and b64(payload)[:24] not in blob and row.prediction_seal_id not in blob
        assert not any(k for k in s if "size" in k or "bytes" in k)
        seen.append({k: v for k, v in s.items() if v is not None and not k.endswith("_at") and k not in ("id", "result_deadline", "protocol_seal_id")})
        w.post(w.lab, f"/studies/{sid}/result", {"payload_b64": b64(RESULT), "protocol_sha256": PROTO_SHA})
    assert seen[0] == seen[1]
    for e in db.execute(select(EventLog).where(EventLog.type.like("blindvalidation.%"))).scalars():
        assert set(e.payload) <= {"study_id", "team_id", "lab_id", "state", "type"}


def test_team_held_key_result_waits_until_the_team_opens(w):
    sealed, key = team_sealed()
    sid = w.to("result", sealed)
    team = w.get(w.team, f"/studies/{sid}")
    assert team["state"] == "result_in" and team["waiting_on"] == "team" and team["actions"] == ["open_prediction"] and team["open_by"]
    # the team cannot peek at the result first, by any route
    w.get(w.team, f"/studies/{sid}/opened", 409)
    assert w.c.get(f"/v1/seal/{team['result_seal_id']}", headers=auth(w.team)).status_code == 404
    assert w.c.get(f"/v1/seal/{team['result_seal_id']}/payload", headers=auth(w.team)).status_code in (403, 404)
    w.post(w.team, f"/studies/{sid}/open", {"key_b64": b64(os.urandom(64))}, 400)
    w.post(w.lab, f"/studies/{sid}/open", {"key_b64": key}, 403)
    assert w.post(w.team, f"/studies/{sid}/open", {"key_b64": key})["state"] == "opened"
    assert base64.b64decode(w.get(w.lab, f"/studies/{sid}/opened")["prediction_b64"]) == SECRET


def test_an_opening_that_does_not_match_the_commitment_is_refused():
    sealed, key = team_sealed(b"A")
    other, _ = team_sealed(b"B")
    ct = base64.b64decode(sealed["payload_b64"])
    assert opening.open_prediction_bytes(ct, key, sealed["commitment"]) == b"A"
    with pytest.raises(Exception, match="does not match what was sealed"):
        opening.open_prediction_bytes(ct, key, other["commitment"])


def test_team_that_never_opens_is_recorded_as_withholding_and_may_still_open_late(w, db):
    sealed, key = team_sealed()
    sid = w.to("result", sealed)
    now = utcnow()
    assert api.advance_due(db, now + timedelta(days=5))["reminders"] == 1
    assert api.advance_due(db, now + timedelta(days=5))["reminders"] == 0  # once
    assert api.advance_due(db, now + timedelta(days=8))["opened"] == 1
    db.commit()
    s = w.get(w.lab, f"/studies/{sid}")
    assert s["state"] == "opened" and s["prediction_withheld"] is True
    out = w.get(w.lab, f"/studies/{sid}/opened")
    assert out["prediction_b64"] is None and base64.b64decode(out["result_b64"]) == RESULT
    assert "open_prediction" in w.get(w.team, f"/studies/{sid}")["actions"]
    assert w.post(w.team, f"/studies/{sid}/open", {"key_b64": key})["prediction_withheld"] is True  # as sealed
    assert base64.b64decode(w.get(w.lab, f"/studies/{sid}/opened")["prediction_b64"])
    assert "open_prediction" not in w.get(w.team, f"/studies/{sid}")["actions"]
    assert w.get(w.lab, f"/studies/{sid}")["readings"]["opened_late"] is True


def test_nobody_can_stop_publication(w, db):
    sid = w.to("result")
    api.advance_due(db, utcnow() + timedelta(days=13))
    w.get(w.other, f"/public/{sid}", 404)
    assert api.advance_due(db, utcnow() + timedelta(days=15))["published"] == 1
    db.commit()
    assert w.get(w.other, f"/public/{sid}")["published"] is True
    assert w.get(w.lab, f"/studies/{sid}")["actions"] == ["add_reading"]


def test_terms_must_be_accepted(w):
    w.post(w.team, "/studies", {"title": "t", "agree_publication": False}, 400)
    w.post(w.team, "/studies", {"title": "t"}, 422)
    sid = w.to("lab_invited")
    for body in ({"agree_publication": True, "independent": False}, {"agree_publication": False, "independent": True}):
        w.post(w.lab, f"/studies/{sid}/lab/accept", body, 400)


@pytest.mark.parametrize("how", ["decline", "withdraw-invitation", "withdraw", "silence"])
def test_losing_a_lab_frees_the_study_for_another(w, db, make_user, how):
    sid = w.to("lab_accepted" if how == "withdraw" else "lab_invited")
    if how == "silence":
        api.advance_due(db, utcnow() + timedelta(days=15))
        db.commit()
    elif how == "withdraw-invitation":
        w.post(w.team, f"/studies/{sid}/lab/{how}")
    else:
        w.post(w.lab, f"/studies/{sid}/lab/{how}", {"note": "No capacity"} if how == "withdraw" else None)
    s = w.get(w.team, f"/studies/{sid}")
    assert s["state"] == "prediction_sealed" and s["lab_id"] is None and "invite_lab" in s["actions"]
    w.get(w.lab, f"/studies/{sid}", 404)  # no longer theirs
    w.post(w.team, f"/studies/{sid}/lab", {"lab_id": w.lab.id}, 409)  # not asked twice
    w.post(w.team, f"/studies/{sid}/prediction", {"payload_b64": b64(b"new")}, 409)  # nor re-sealed after a lab was asked
    w.post(w.team, f"/studies/{sid}/lab", {"lab_id": make_user("Other lab").id})


def test_protocol_changes_and_versions(w):
    sid = w.to("protocol_sealed")
    w.post(w.lab, f"/studies/{sid}/protocol/request-changes", {"note": "   "}, 400)
    s = w.post(w.lab, f"/studies/{sid}/protocol/request-changes", {"note": "Five replicates, please."})
    assert s["state"] == "lab_accepted"
    assert w.get(w.team, f"/studies/{sid}")["change_request"] == "Five replicates, please."
    new = b"SPR assay, 5 replicates"
    assert w.post(w.team, f"/studies/{sid}/protocol", {"payload_b64": b64(new)})["protocol_version"] == 2
    w.post(w.lab, f"/studies/{sid}/protocol/agree", {"protocol_sha256": PROTO_SHA}, 409)  # an older version
    w.post(w.lab, f"/studies/{sid}/protocol/agree", {"protocol_sha256": hashlib.sha256(new).hexdigest()})
    w.post(w.team, f"/studies/{sid}/protocol", {"payload_b64": b64(PROTO)}, 409)


def test_team_cannot_bury_a_running_study_but_time_ends_it(w, db):
    assert w.post(w.team, f"/studies/{w.to('protocol_sealed')}/cancel")["state"] == "cancelled"
    sid = w.to("protocol_agreed")
    w.post(w.team, f"/studies/{sid}/cancel", None, 409)
    end = w.row(sid).result_deadline
    w.post(w.team, f"/studies/{sid}/deadline", {"result_deadline": (utcnow() + timedelta(days=2)).isoformat()}, 400)  # only later
    w.post(w.team, f"/studies/{sid}/deadline", {"result_deadline": (utcnow() + timedelta(days=90)).isoformat()})
    assert api.advance_due(db, utcnow() + timedelta(days=61))["expired"] == 0 and end
    assert api.advance_due(db, utcnow() + timedelta(days=91))["expired"] == 1
    db.commit()
    s = w.get(w.lab, f"/studies/{sid}")
    assert s["state"] == "expired" and s["actions"] == [] and s["waiting_on"] is None
    w.post(w.lab, f"/studies/{sid}/result", {"payload_b64": b64(RESULT), "protocol_sha256": PROTO_SHA}, 409)


def test_lab_withdraws_during_the_experiment_with_a_reason(w):
    sid = w.to("protocol_agreed")
    w.post(w.lab, f"/studies/{sid}/lab/withdraw", {"note": "The instrument broke."})
    s = w.get(w.team, f"/studies/{sid}")
    assert s["state"] == "withdrawn" and s["ended_note"] == "The instrument broke."


# ---- who may do what ------------------------------------------------------------------------------------------
def test_permission_matrix(w, make_user):
    sid = w.to("protocol_sealed")
    bodies = {"prediction": {"payload_b64": b64(b"x")}, "lab": {"lab_id": w.other.id}, "lab/withdraw-invitation": None,
              "cancel": None, "protocol": {"payload_b64": b64(b"x")}, "fund": None, "open": {"key_b64": "AA=="},
              "deadline": {"result_deadline": "2030-01-01T00:00:00Z"}}
    lab_only = {"lab/accept": {"agree_publication": True, "independent": True}, "lab/decline": None,
                "lab/withdraw": {"note": "n"}, "protocol/agree": {"protocol_sha256": PROTO_SHA},
                "protocol/request-changes": {"note": "n"}, "result": {"payload_b64": b64(b"x"), "protocol_sha256": PROTO_SHA}}
    for path, body in {**bodies, **lab_only, "reading": {"reading": "held"}, "publish": None}.items():
        w.post(w.other, f"/studies/{sid}/{path}", body, 404)
    for path, body in bodies.items():
        w.post(w.lab, f"/studies/{sid}/{path}", body, 403)
    for path, body in lab_only.items():
        w.post(w.team, f"/studies/{sid}/{path}", body, 403)
    for path in ("", "/protocol", "/opened", "/lab-candidates"):
        w.get(w.other, f"/studies/{sid}{path}", 404)
    w.get(w.lab, f"/studies/{sid}/lab-candidates", 403)
    bot = make_user("Bot", is_agent=True)
    assert w.c.post(f"{B}/studies", json={"title": "t", "agree_publication": True}, headers=auth(bot)).status_code == 403


def test_flag_off_hides_every_route(w, monkeypatch):
    sid = w.new()
    monkeypatch.setenv("AGORA_FLAG_BLINDVALIDATION", "0")
    for path in ("/studies", f"/studies/{sid}", "/public", "/options"):
        w.get(w.team, path, 404)


@pytest.mark.parametrize("body,code", [
    ({"title": "   "}, 400), ({"title": "x" * 201}, 422), ({"title": "t", "price_minor": -1}, 422),
    ({"title": "t", "currency": "XXX"}, 400), ({"title": "t", "price_minor": 10**12}, 422),
    ({"title": "t", "result_deadline": "2020-01-01T00:00:00Z"}, 400), ({"title": "t", "result_deadline": "2099-01-01T00:00:00Z"}, 400)])
def test_bad_input(w, body, code):
    w.post(w.team, "/studies", {"agree_publication": True, **body}, code)


def test_bad_payloads(w):
    sid = w.new()
    for body, code in (({"payload_b64": "not base64!"}, 400), ({"payload_b64": ""}, 422),
                       ({"payload_b64": b64(b"x"), "custody": "team"}, 400), ({"payload_b64": b64(b"x"), "custody": "me"}, 422),
                       ({"payload_b64": b64(b"x" * 1_000_001)}, (400, 413))):
        r = w.c.post(f"{B}/studies/{sid}/prediction", json=body, headers=auth(w.team))
        assert r.status_code in (code if isinstance(code, tuple) else (code,)), r.text


# ---- finding a lab --------------------------------------------------------------------------------------------
def test_candidates_leave_out_ties_without_saying_who_or_why(w, db, make_user, monkeypatch):
    from agora.core.groups import create_group
    from agora.modules.moderation.models import Block
    from agora.modules.search import api as search

    friend, blocker, bot, free = make_user("Friend"), make_user("Blocker"), make_user("Bot", is_agent=True), make_user("Free Lab")
    create_group(db, "same", w.team.id, member_ids=[friend.id])
    db.add(Block(blocker_id=blocker.id, blocked_id=w.team.id))
    db.commit()
    ids = [friend.id, blocker.id, bot.id, free.id, w.team.id]
    monkeypatch.setattr(search, "search", lambda db, v, q, k, n: {"results": [{"id": i} for i in ids]})
    sid = w.to("prediction_sealed")
    out = w.get(w.team, f"/studies/{sid}/lab-candidates?q=lab")
    assert [p["display_name"] for p in out["people"]] == ["Free Lab"] and out["left_out"] is True
    r = w.post(w.team, f"/studies/{sid}/lab", {"lab_id": blocker.id}, 400)
    assert "block" not in r["detail"] and "not available" in r["detail"]
    w.post(w.team, f"/studies/{sid}/lab", {"lab_id": friend.id}, 400)
    w.post(w.team, f"/studies/{sid}/lab", {"lab_id": bot.id}, 404)
    w.post(w.team, f"/studies/{sid}/lab", {"lab_id": "nobody"}, 404)


def test_a_tie_formed_after_the_invitation_stops_the_acceptance(w, db):
    from agora.core.groups import create_group

    sid = w.to("lab_invited")
    create_group(db, "later", w.team.id, member_ids=[w.lab.id])
    db.commit()
    w.post(w.lab, f"/studies/{sid}/lab/accept", {"agree_publication": True, "independent": True}, 400)


# ---- money ----------------------------------------------------------------------------------------------------
def _fund(w, sid):
    from agora.modules.escrow import api as escrow

    deal = w.row(sid).deal_id
    escrow.sign(w.db, deal, w.team.id)
    escrow.mark_funded(w.db, deal)
    w.db.commit()


def test_paid_study_waits_for_the_money_then_pays_whatever_the_result(w, db):
    from agora.core import sideeffects
    from agora.modules.escrow import api as escrow

    sid = w.to("protocol_agreed", price_minor=50_000)
    s = w.get(w.team, f"/studies/{sid}")
    assert s["waiting_on"] == "team" and s["actions"] == ["fund", "cancel"] and s["deal_id"]
    assert w.get(w.lab, f"/studies/{sid}")["actions"] == ["withdraw"]
    w.post(w.lab, f"/studies/{sid}/result", {"payload_b64": b64(RESULT), "protocol_sha256": PROTO_SHA}, 409)
    _fund(w, sid)
    assert w.get(w.lab, f"/studies/{sid}")["actions"] == ["submit_result", "withdraw"]
    assert any("funded" in n["title"] for n in w.notices(w.lab))
    w.post(w.team, f"/studies/{sid}/cancel", None, 409)
    done = w.post(w.lab, f"/studies/{sid}/result", {"payload_b64": b64(RESULT), "protocol_sha256": PROTO_SHA})
    assert done["payment_state"] == "released"
    sideeffects.drain(db)
    assert escrow.deal_status(db, done["deal_id"])["milestones"][0]["state"] == "released"


def test_funded_money_goes_back_when_the_lab_withdraws_or_is_late(w, db):
    from agora.modules.escrow import api as escrow

    for how in ("withdraw", "late"):
        sid = w.to("protocol_agreed", price_minor=50_000)
        _fund(w, sid)
        if how == "withdraw":
            w.post(w.lab, f"/studies/{sid}/lab/withdraw", {"note": "Sorry"})
        else:
            api.advance_due(db, utcnow() + timedelta(days=61))
            db.commit()
        row = w.row(sid)
        assert row.payment_state == "refunded", how
        assert escrow.deal_status(db, row.deal_id)["milestones"][0]["state"] in ("refunded", "releasing"), how


def test_money_paid_after_the_study_ended_goes_straight_back(w, db):
    sid = w.to("protocol_agreed", price_minor=50_000)
    w.post(w.lab, f"/studies/{sid}/lab/withdraw", {"note": "Sorry"})
    _fund(w, sid)
    assert w.row(sid).payment_state == "refunded"


def test_a_pending_identity_check_does_not_stop_the_lab_from_handing_in(w, db, monkeypatch):
    from agora.core.errors import Conflict
    from agora.modules.escrow import api as escrow

    sid = w.to("protocol_agreed", price_minor=50_000)
    _fund(w, sid)

    def refuse(*a, **k):
        raise Conflict("the payment partner's identity check is still pending")

    monkeypatch.setattr(escrow, "release_on_check", refuse)
    s = w.post(w.lab, f"/studies/{sid}/result", {"payload_b64": b64(RESULT), "protocol_sha256": PROTO_SHA})
    assert s["state"] == "opened" and s["payment_state"] == "pending"


def test_without_escrow_only_unpaid_studies(w, db, monkeypatch):
    from agora.core import release

    paid = w.to("protocol_sealed", price_minor=50_000)
    monkeypatch.setenv("AGORA_PAYMENTS_ACTIVATED", "0")
    release.reload()
    assert w.get(w.team, "/options")["paid_available"] is False
    r = w.post(w.team, "/studies", {"title": "t", "price_minor": 100, "agree_publication": True}, 409)
    assert "not available" in r["detail"]
    w.post(w.lab, f"/studies/{paid}/protocol/agree", {"protocol_sha256": PROTO_SHA}, 409)
    assert w.post(w.team, f"/studies/{paid}/cancel")["state"] == "cancelled"
    sid = w.to("result")  # the unpaid path needs no money module at all
    assert w.get(w.lab, f"/studies/{sid}")["state"] == "opened"


def test_without_the_seal_module_the_feature_is_off(w, monkeypatch):
    from agora.core import release

    sid = w.new()
    monkeypatch.setenv("AGORA_FEATURE_SEAL", "off")
    release.reload()
    r = w.c.post(f"{B}/studies/{sid}/prediction", json={"payload_b64": b64(SECRET)}, headers=auth(w.team))
    assert r.status_code == 404 and not release.is_running("blindvalidation")  # the manifest: requires seal
    assert w.row(sid).state == "draft"


# ---- account closed -------------------------------------------------------------------------------------------
def _delete(w, who):
    events.publish(w.db, "user.deleted", {"user_id": who.id})
    w.db.commit()


@pytest.mark.parametrize("state,after", [("lab_invited", "prediction_sealed"), ("protocol_agreed", "withdrawn")])
def test_lab_account_closed(w, db, state, after):
    sid = w.to(state)
    _delete(w, w.lab)
    s = w.get(w.team, f"/studies/{sid}")
    assert s["state"] == after and w.lab.id not in json.dumps(s) and w.lab.id not in (w.row(sid).past_lab_ids or [])
    assert w.notices(w.team)[0]["data"]["study_id"] == sid


def test_team_account_closed(w, db):
    running, opened = w.to("protocol_agreed"), w.to("result")
    sealed, _ = team_sealed()
    waiting = w.to("result", sealed)
    _delete(w, w.team)
    assert w.get(w.lab, f"/studies/{running}")["state"] == "cancelled" == w.get(w.lab, f"/studies/{waiting}")["state"]
    s = w.get(w.lab, f"/studies/{opened}")
    assert s["title"] == "[deleted]" and w.team.id not in json.dumps(s)
    out = w.get(w.lab, f"/studies/{opened}/opened")
    assert out["prediction_b64"] is None and base64.b64decode(out["result_b64"]) == RESULT
    assert api.advance_due(db, utcnow() + timedelta(days=100))


def test_lab_account_closed_while_the_team_should_open(w, db):
    sealed, key = team_sealed()
    sid = w.to("result", sealed)
    _delete(w, w.lab)
    assert w.get(w.team, f"/studies/{sid}")["state"] == "withdrawn"
    w.post(w.team, f"/studies/{sid}/open", {"key_b64": key}, 409)


def test_export_covers_both_roles(w, db):
    sid = w.to("protocol_agreed")
    team, lab = api.export_user_data(db, w.team.id)["studies"], api.export_user_data(db, w.lab.id)["studies"]
    assert base64.b64decode(team[0]["my_contents"]["prediction_b64"]) == SECRET
    assert lab[0]["id"] == sid and lab[0]["my_contents"] == {}
    w.post(w.lab, f"/studies/{sid}/result", {"payload_b64": b64(RESULT), "protocol_sha256": PROTO_SHA})
    assert base64.b64decode(api.export_user_data(db, w.lab.id)["studies"][0]["my_contents"]["result_b64"]) == RESULT


def test_the_job_is_registered_and_one_bad_row_does_not_stop_it(w, db, monkeypatch):
    from agora import jobs

    assert "blindvalidation.advance_due" in {j.name for j in jobs.all_jobs()} if hasattr(jobs, "all_jobs") else api.PERIODIC_JOBS
    w.to("result")
    w.to("result")
    real, calls = lifecycle.publish, []

    def flaky(db, s):
        calls.append(s.id)
        if len(calls) == 1:
            raise RuntimeError("boom")
        real(db, s)

    monkeypatch.setattr(lifecycle, "publish", flaky)
    assert api.advance_due(db, utcnow() + timedelta(days=15))["published"] == 1


def test_the_server_opens_what_the_browser_sealed():
    """The vector was made by the web client (web/src/lib/blindvalidation/seal.ts), whose own test opens it too."""
    from pathlib import Path

    path = Path(__file__).parents[3] / "web/src/lib/blindvalidation/__tests__/vector.json"
    if not path.exists():
        pytest.skip("the web app is not checked out beside the services")
    v = json.loads(path.read_text())
    plain = opening.open_prediction_bytes(base64.b64decode(v["payload_b64"]), v["key_b64"], v["commitment"])
    assert json.loads(plain)["text"] == v["text"] and len(plain) == 4096

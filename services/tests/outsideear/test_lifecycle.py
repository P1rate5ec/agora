"""Retention, keys, accounts that go away, reports and thank-yous."""
import json
from datetime import UTC, datetime, timedelta

import pytest
from cryptography.fernet import Fernet

from agora.core import events
from agora.core.config import get_settings
from agora.modules.moderation.models import Report
from agora.modules.outsideear import api, crypto, lifecycle
from agora.modules.outsideear.models import (
    Adviser,
    Bar,
    Conversation,
    EarMessage,
    EarReport,
    EarRequest,
    Offer,
    Thanks,
)
from tests.conftest import auth
from tests.outsideear.helpers import SITUATION, _ask, _match, _offered, notices

V = "/v1/outsideear"
LONG = "Thank you, your advice helped me keep my first authorship."


def _age(db, row, **when):
    for k, days in when.items():
        setattr(row, k, datetime.now(UTC) - timedelta(days=days))
    db.commit()


# ---------------------------------------------------------------- retention
def test_a_closed_conversation_is_erased_with_everything_about_it(client, world, db):
    cid, clean = _match(client, world)
    client.post(f"{V}/conversations/{cid}/messages", json={"body": "Hi"}, headers=auth(clean))
    lifecycle.tick(db)
    db.commit()
    assert notices(db, world["req"])
    client.post(f"{V}/conversations/{cid}/close", headers=auth(world["req"]))
    client.post(f"{V}/conversations/{cid}/thanks", json={"text": "Thanks"}, headers=auth(world["req"]))
    api.purge_expired(db)
    db.commit()
    assert db.query(EarMessage).count() == 1  # a week of grace, for a report made right after closing
    _age(db, db.get(Conversation, cid), closed_at=8)
    api.purge_expired(db)
    db.commit()
    for model in (Conversation, EarMessage, EarRequest, Offer, Thanks):
        assert db.query(model).count() == 0, model
    assert notices(db, world["req"]) == [] and notices(db, clean) == []


def test_text_goes_the_day_a_conversation_expires(client, world, db):
    cid, clean = _match(client, world)
    client.post(f"{V}/conversations/{cid}/messages", json={"body": "Hi"}, headers=auth(clean))
    _age(db, db.get(Conversation, cid), expires_at=1)
    assert api.purge_expired(db) == 1
    db.commit()
    assert db.query(EarMessage).count() == 0
    assert client.get(f"{V}/conversations/{cid}", headers=auth(clean)).json()["status"] == "closed"


def test_an_unanswered_or_closed_question_is_erased(client, world, db):
    unanswered = _ask(client, world, parties=("inst-clean.org", "boss@uni-boss.edu"))["id"]
    closed = _ask(client, world)["id"]
    client.post(f"{V}/requests/{closed}/close", headers=auth(world["req"]))
    assert _offered(client, world) == set()
    _age(db, db.get(EarRequest, unanswered), search_until=11)
    _age(db, db.get(EarRequest, closed), closed_at=8)
    assert api.purge_expired(db) == 2
    db.commit()
    assert db.query(EarRequest).count() == db.query(Offer).count() == 0


def test_a_running_question_is_not_erased(client, world, db):
    _ask(client, world)
    assert api.purge_expired(db) == 0
    assert db.query(EarRequest).count() == 1


# ---------------------------------------------------------------- keys
def test_keys_have_versions_and_rotate(client, world, db, monkeypatch):
    old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    legacy = Fernet(old).encrypt(b"written before versions").decode()
    monkeypatch.setenv("AGORA_OUTSIDEEAR_KEY", old)
    rid = _ask(client, world)["id"]
    monkeypatch.setenv("AGORA_OUTSIDEEAR_KEY", f"{new}, {old}")
    assert crypto.dec(legacy) == "written before versions"
    assert client.get(f"{V}/requests/{rid}", headers=auth(world["req"])).json()["situation"] == SITUATION
    assert lifecycle.rotate_keys(db) == 2  # the situation and the people to avoid
    db.commit()
    assert lifecycle.rotate_keys(db) == 0
    monkeypatch.setenv("AGORA_OUTSIDEEAR_KEY", new)
    assert client.get(f"{V}/requests/{rid}", headers=auth(world["req"])).json()["situation"] == SITUATION


def test_a_lost_key_shows_a_note_not_an_error(client, world, db, monkeypatch):
    rid = _ask(client, world)["id"]
    monkeypatch.setenv("AGORA_OUTSIDEEAR_KEY", Fernet.generate_key().decode())
    r = client.get(f"{V}/requests/{rid}", headers=auth(world["req"]))
    assert r.status_code == 200 and r.json()["situation"] == crypto.UNREADABLE
    assert api.export_user_data(db, world["req"].id)["requests"][0]["situation"] == crypto.UNREADABLE
    client.post(f"{V}/requests/{rid}/close", headers=auth(world["req"]))
    assert client.post(f"{V}/requests/{rid}/again", headers=auth(world["req"])).status_code == 409
    api.delete_user_data(db, world["req"].id)


@pytest.mark.parametrize("key", ["", "not-a-key"])
def test_production_refuses_to_store_without_a_key(client, world, db, monkeypatch, key):
    monkeypatch.setenv("AGORA_OUTSIDEEAR_KEY", key)
    monkeypatch.setattr(type(get_settings()), "is_production", property(lambda s: True))
    r = client.post(f"{V}/requests", json={"situation": SITUATION, "topics": "x"}, headers=auth(world["req"]))
    assert r.status_code == 503 and "not set up" in r.json()["detail"]
    assert db.query(EarRequest).count() == 0


# ---------------------------------------------------------------- accounts
def test_a_deleted_adviser_leaves_a_question_that_can_be_asked_again(client, world, db):
    cid, clean = _match(client, world)
    rid = db.get(Conversation, cid).request_id
    client.post(f"{V}/conversations/{cid}/messages", json={"body": "adviser words"}, headers=auth(clean))
    events.publish(db, "user.deleted", {"user_id": clean.id})
    db.commit()
    db.expire_all()
    c = db.get(Conversation, cid)
    assert clean.id not in json.dumps({k: str(v) for k, v in vars(c).items()}) and "Penclean" not in str(c.adviser_persona)
    assert db.query(EarMessage).count() == 0
    [mine] = client.get(f"{V}/requests", headers=auth(world["req"])).json()
    assert mine["id"] == rid and mine["status"] == "closed" and mine["can_ask_again"]


def test_a_deleted_asker_leaves_no_trace_of_what_they_wrote(client, world, db):
    cid, clean = _match(client, world)
    client.post(f"{V}/conversations/{cid}/messages", json={"body": "asker words"}, headers=auth(world["req"]))
    client.post(f"{V}/conversations/{cid}/thanks", json={"text": "Thanks"}, headers=auth(world["req"]))
    events.publish(db, "user.deleted", {"user_id": world["req"].id})
    db.commit()
    assert db.query(EarRequest).filter(EarRequest.requester_id == world["req"].id).count() == 0
    row = db.query(EarRequest).one()
    assert (row.situation_enc, row.named_parties_enc, row.topics) == ("", "", "")
    assert db.query(EarMessage).count() == db.query(Thanks).count() == 0
    assert client.get(f"{V}/conversations", headers=auth(clean)).json()[0]["status"] == "closed"
    events.publish(db, "user.deleted", {"user_id": clean.id})
    db.commit()
    assert db.query(Conversation).count() == 0


@pytest.mark.parametrize("event", ["user.banned", "user.deactivated"])
def test_an_adviser_who_goes_away_hands_questions_on(client, world, db, event):
    view = _ask(client, world)
    clean = world["adv"]["clean"]
    events.publish(db, event, {"user_id": clean.id})
    db.commit()
    db.expire_all()
    assert db.query(Adviser).filter_by(user_id=clean.id).one().active is False
    assert db.query(Offer).filter_by(adviser_id=clean.id).one().status == "withdrawn"
    assert db.get(EarRequest, view["id"]).status == "no_match"


def test_a_suspended_asker_closes_their_question(client, world, db):
    view = _ask(client, world)
    events.publish(db, "user.banned", {"user_id": world["req"].id})
    db.commit()
    db.expire_all()
    assert db.get(EarRequest, view["id"]).status == "closed" and _offered(client, world) == set()


def test_the_export_says_nothing_about_the_other_side(client, world, db):
    cid, clean = _match(client, world)
    client.post(f"{V}/conversations/{cid}/messages", json={"body": "asker words"}, headers=auth(world["req"]))
    client.post(f"{V}/conversations/{cid}/thanks", json={"text": "So kind"}, headers=auth(world["req"]))
    theirs, own = api.export_user_data(db, clean.id), api.export_user_data(db, world["req"].id)
    blob = json.dumps(theirs)
    for s in (world["req"].id, "asker words", "SmallFinch", SITUATION, "So kind"):
        assert s not in blob
    assert clean.id not in json.dumps(own) and "Penclean" not in json.dumps(own)
    assert own["conversations"][0]["my_thanks"] == "So kind"


# ---------------------------------------------------------------- reports
def _report(client, who, cid, **body):
    r = client.post(f"{V}/conversations/{cid}/report", json={"reason": "harassment", "note": "They threatened me", **body}, headers=auth(who))
    assert r.status_code == 200, r.text


def test_staff_can_act_on_a_reported_asker_without_learning_who_it_is(client, world, db, make_user):
    cid, clean = _match(client, world)
    client.post(f"{V}/conversations/{cid}/messages", json={"body": "awful words"}, headers=auth(world["req"]))
    _report(client, clean, cid, include_messages=True)
    asker, mod = world["req"], make_user("Mod")
    hidden = [asker.id, asker.email, asker.display_name, "SmallFinch", clean.id, clean.email]
    [general] = db.query(Report).filter(Report.target_id.like("outsideear_report:%")).all()
    assert general.target_user_id is None and general.reporter_id is None and general.reason == "harassment"
    assert "threatened" not in general.details
    h = auth(mod, "moderator")
    queue = client.get(f"{V}/admin/reports", headers=h)
    [item] = queue.json()
    opened = client.post(f"{V}/admin/reports/{item['id']}/open", json={"reason": "reading a new report"}, headers=h)
    assert opened.json()["messages"] == [{"role": "requester", "body": "awful words"}] and opened.json()["note"] == "They threatened me"
    done = client.post(f"{V}/admin/reports/{item['id']}/resolve", json={"action": "remove"}, headers=h)
    general_queue = client.get("/v1/moderation/queue", headers=h)
    for r in (queue, opened, done, general_queue):
        for s in hidden:
            assert s not in r.text
    assert db.query(Bar).one().user_id == asker.id
    r = client.post(f"{V}/requests", json={"situation": SITUATION, "topics": "x"}, headers=auth(asker))
    assert r.status_code == 403
    assert client.get(f"{V}/conversations/{cid}", headers=auth(clean)).json()["status"] == "closed"
    client.post(f"{V}/admin/reports/{item['id']}/resolve", json={"action": "dismiss"}, headers=h)
    assert client.post(f"{V}/requests", json={"situation": SITUATION, "topics": "x"}, headers=auth(asker)).status_code == 201


def test_only_an_admin_opens_an_identity_and_it_is_on_record(client, world, db, make_user):
    from agora.modules.staffaudit.models import StaffAccess

    cid, clean = _match(client, world)
    _report(client, clean, cid, reason="self_harm")
    rid = db.query(EarReport).one().id
    url, body = f"{V}/admin/reports/{rid}/identity", {"reason": "danger to life, calling local services"}
    assert client.post(url, json=body, headers=auth(make_user("Mod"), "moderator")).status_code == 403
    admin = auth(make_user("Admin"), "admin")
    assert client.post(url, json={"reason": "x"}, headers=admin).status_code == 422
    assert client.post(url, json=body, headers=admin).json() == {"user_id": world["req"].id, "display_name": "Junior Person"}
    rows = db.query(StaffAccess).filter_by(action="outsideear.open_identity").all()
    assert any(world["req"].id in r.subject_user_ids and r.reason for r in rows)


def test_a_reported_adviser_is_in_the_general_queue_by_account_without_the_reporter(client, world, db):
    cid, clean = _match(client, world)
    _report(client, world["req"], cid, close=True)
    [general] = db.query(Report).filter(Report.target_id.like("outsideear_report:%")).all()
    assert general.target_user_id == clean.id and general.reporter_id is None
    rep = db.query(EarReport).one()
    assert world["req"].id not in "".join(crypto.dec(x) for x in (rep.reported_user_enc, rep.note_enc)) and rep.evidence_enc is None
    assert db.get(Conversation, cid).status == "closed"


def test_a_report_right_after_the_other_side_closed_can_still_attach_messages(client, world, db):
    cid, clean = _match(client, world)
    client.post(f"{V}/conversations/{cid}/messages", json={"body": "awful words"}, headers=auth(clean))
    client.post(f"{V}/conversations/{cid}/close", headers=auth(clean))
    _report(client, world["req"], cid, include_messages=True)
    assert "awful words" in crypto.dec(db.query(EarReport).one().evidence_enc)


def test_a_report_is_kept_when_the_general_queue_fails(client, world, db, monkeypatch):
    from agora.modules.moderation import api as mod_api

    monkeypatch.setattr(mod_api, "system_report", lambda *a, **k: 1 / 0)
    cid, clean = _match(client, world)
    _report(client, clean, cid)
    _report(client, clean, cid, reason="spam")  # again: the same report, updated
    assert db.query(EarReport).one().reason == "spam"


def test_members_cannot_reach_the_staff_routes(client, world):
    assert client.get(f"{V}/admin/reports", headers=auth(world["req"])).status_code == 403


# ---------------------------------------------------------------- thank-yous
def _thank(client, world, cid, clean, accept=True):
    r = client.post(f"{V}/conversations/{cid}/thanks", json={"text": LONG, "count_on_profile": True, "reveal_identity_ack": True},
                    headers=auth(world["req"]))
    assert r.status_code == 201, r.text
    return client.post(f"{V}/conversations/{cid}/thanks/profile", json={"accept": accept, "reveal_identity_ack": True}, headers=auth(clean))


def test_a_profile_thank_you_works_with_the_real_assists_and_does_not_name_outside_ear(client, world, db):
    from agora.modules.assists.models import Assist

    cid, clean = _match(client, world)
    r = _thank(client, world, cid, clean)
    assert r.status_code == 200, r.text
    a = db.query(Assist).one()
    assert (a.giver_id, a.receiver_id, a.context_kind, a.context_id) == (world["req"].id, clean.id, "other", None)
    assert "ear" not in f"{a.context_kind} {a.context_id} {a.help_kind}"


def test_a_profile_thank_you_survives_assists_being_off(client, world, db, monkeypatch):
    from agora.core.release_gate import FeatureUnavailable
    from agora.modules.assists import api as assists_api

    def off(*a, **k):
        raise FeatureUnavailable("assists")

    monkeypatch.setattr(assists_api, "give", off)
    cid, clean = _match(client, world)
    r = _thank(client, world, cid, clean)
    assert r.status_code == 409 and "private note stays" in r.json()["detail"]
    view = client.get(f"{V}/conversations/{cid}", headers=auth(clean)).json()
    assert view["thanks"].pop("id")  # what a report about it names
    assert view["thanks"] == {"text": LONG, "profile": "asked"}


def test_a_refused_profile_thank_you_is_not_reported_back(client, world):
    cid, clean = _match(client, world)
    assert _thank(client, world, cid, clean, accept=False).json() == {"profile": "declined"}
    assert client.get(f"{V}/conversations/{cid}", headers=auth(world["req"])).json()["thanks"]["profile"] == "asked"


def test_a_block_is_not_visible_through_a_thank_you(client, world, db):
    from agora.modules.moderation.models import Block

    cid, clean = _match(client, world)
    db.add(Block(blocker_id=world["req"].id, blocked_id=clean.id))
    db.commit()
    r = client.post(f"{V}/conversations/{cid}/thanks", json={"text": LONG, "count_on_profile": True, "reveal_identity_ack": True},
                    headers=auth(world["req"]))
    assert r.status_code == 201 and r.json() == {"thanked": True, "profile": "asked"}

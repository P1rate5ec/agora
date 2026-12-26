"""Reports over HTTP: whose they are, what they may reveal, when they are out of date, and deals."""
from __future__ import annotations

import hashlib
import json

import pytest

from agora.core import events
from agora.modules.cleantitle import api
from agora.modules.cleantitle.findings import CONFLICT_CODES, TEXTS, WARNING_CODES
from agora.modules.cleantitle.models import CleanReport
from agora.modules.ipregistry import api as ip
from agora.modules.notifications.models import NotificationItem
from tests.conftest import auth


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.setenv("AGORA_FLAG_CLEANTITLE", "1")
    monkeypatch.setenv("AGORA_FLAG_IP_TITLES", "1")


def _title(db, u, name, licence="MIT", kind="model", **meta):
    t = ip.create_title(db, u.id, kind, name, hashlib.sha256(name.encode()).hexdigest(), meta=meta)
    if licence:
        ip.attach_terms(db, t["id"], u.id, licence)
    db.commit()
    return t["id"]


def _call(client, method, who, path, body=None, status=200):
    r = client.request(method, f"/v1/cleantitle/{path}", headers=auth(who), json=body)
    assert r.status_code == status, r.text
    return r.json() if r.content else None


def _deal(monkeypatch, *people, state="proposed"):
    from agora.modules.escrow import api as escrow_api

    def status(db, d):
        if d != "d1":
            raise ValueError("unknown")
        return {"created_by": people[0].id, "seller_id": people[0].id, "buyer_id": people[1].id, "state": state}

    monkeypatch.setattr(escrow_api, "deal_status", status)


def test_every_finding_says_what_to_do():
    assert set(TEXTS) >= CONFLICT_CODES | WARNING_CODES
    assert all(len(a) > 10 and len(b) > 10 for a, b in TEXTS.values())


def test_report_explains_with_links_and_next_steps(client, db, make_user):
    u = make_user()
    model, data = _title(db, u, "M"), _title(db, u, "D", "research-only", "dataset")
    ip.add_derived_from(db, model, u.id, parent_item_id=data, evidence=["https://example.org/mail", "a note"])
    ip.add_derived_from(db, model, u.id, external={"name": "Web set", "url": "https://example.org/set"}, consent_ref="x")
    db.commit()
    r = _call(client, "POST", u, "check", {"item_id": model})
    f = next(f for f in r["findings"] if f["code"] == "research_only")
    assert "permission" in f["next_step"] and f["links"] == [{"label": "Open the item", "title_id": data},
                                                            {"label": "Evidence", "url": "https://example.org/mail"}]
    assert r["status"] == "conflicts" and r["summary"] == "2 conflicts with this use" and r["out_of_date"] is False
    empty = _call(client, "POST", u, "check", {"item_id": data, "purpose": "research"})
    assert empty["status"] == "clean" and empty["summary"].startswith("Nothing to check")


def test_private_sources_are_not_named_at_any_depth(client, db, make_user):
    a, b = make_user(), make_user()
    model, mid, deep = _title(db, a, "Open model", visibility="public"), _title(db, a, "Hidden mid"), _title(db, a, "Hidden deep")
    ip.add_derived_from(db, model, a.id, parent_item_id=mid)
    ip.add_derived_from(db, mid, a.id, parent_item_id=deep)
    ip.add_derived_from(db, mid, a.id, external={"name": "Secret supplier", "url": "https://supplier.example"}, evidence=["https://supplier.example/e"])
    db.commit()
    text = json.dumps(_call(client, "POST", b, "check", {"item_id": model}))
    for secret in ("Hidden", "Secret supplier", "supplier.example", mid, deep):
        assert secret not in text, secret
    assert "(private upstream item)" in text
    assert "Hidden deep" in json.dumps(_call(client, "POST", a, "check", {"item_id": model}))


def test_reports_belong_to_the_requester(client, db, make_user):
    a, b = make_user(), make_user()
    model = _title(db, a, "Open", visibility="public")
    rid = _call(client, "POST", a, "check", {"item_id": model})["report_id"]
    _call(client, "GET", b, f"reports/{rid}", status=404)  # seeing the item is not seeing someone's check of it
    assert _call(client, "GET", b, f"items/{model}/reports")["reports"] == [] == _call(client, "GET", b, "reports")["reports"]
    assert [r["report_id"] for r in _call(client, "GET", a, "reports?limit=1")["reports"]] == [rid]
    _call(client, "DELETE", b, f"reports/{rid}", status=404)
    _call(client, "DELETE", a, f"reports/{rid}", status=204)
    assert db.query(CleanReport).count() == 0


def test_out_of_date(client, db, make_user):
    u = make_user()
    model, data = _title(db, u, "M"), _title(db, u, "D")
    ip.add_derived_from(db, model, u.id, parent_item_id=data)
    db.commit()
    rid = _call(client, "POST", u, "check", {"item_id": model})["report_id"]
    reasons = lambda: _call(client, "GET", u, f"reports/{rid}")["out_of_date_reasons"]
    assert reasons() == []
    ip.attach_terms(db, data, u.id, "research-only")
    db.commit()
    assert reasons() == ["Something it is built on changed."]
    ip.attach_terms(db, model, u.id, "CC0")
    ip.add_derived_from(db, model, u.id, external={"name": "x"})
    db.commit()
    assert reasons() == ["The item's terms changed.", "The item's declared sources changed.", "Something it is built on changed."]


def test_deal(client, db, make_user, monkeypatch):
    a, b, x = make_user(), make_user(), make_user()
    bot, young = make_user(is_agent=True), make_user(adult_confirmed=False)
    model = _title(db, a, "M")
    _deal(monkeypatch, a, b)
    rid = _call(client, "POST", a, "check", {"item_id": model})["report_id"]
    for who, code in ((b, 404), (x, 404), (bot, 403), (young, 403)):
        _call(client, "POST", who, f"reports/{rid}/attach", {"deal_id": "d1"}, code)
    _call(client, "POST", a, f"reports/{rid}/attach", {"deal_id": "other"}, 404)
    _call(client, "POST", a, f"reports/{rid}/attach", {"deal_id": "d1"})
    _call(client, "POST", a, f"reports/{rid}/attach", {"deal_id": "d1"})
    assert [n.kind for n in db.query(NotificationItem).filter_by(user_id=b.id)] == ["cleantitle.report_attached"]
    _call(client, "GET", b, f"reports/{rid}")
    assert len(_call(client, "GET", b, "deals/d1/reports")["reports"]) == 1
    _call(client, "GET", x, "deals/d1/reports", status=404)
    _call(client, "GET", x, f"reports/{rid}", status=404)
    _call(client, "DELETE", a, f"reports/{rid}", status=409)
    old = _call(client, "POST", a, "check", {"item_id": model})["report_id"]
    ip.attach_terms(db, model, a.id, "CC0")
    db.commit()
    _call(client, "POST", a, f"reports/{old}/attach", {"deal_id": "d1"}, 409)
    new = _call(client, "POST", a, "check", {"item_id": model})["report_id"]
    _deal(monkeypatch, a, b, state="completed")
    _call(client, "POST", a, f"reports/{new}/attach", {"deal_id": "d1"}, 409)
    # the requester leaves: the deal keeps its report, everything else goes
    events.publish(db, "user.deleted", {"user_id": a.id})
    db.commit()
    db.expire_all()
    assert [(r.id, r.requested_by) for r in db.query(CleanReport)] == [(rid, None)]
    assert api.reports_for_deal(db, "d1")[0]["out_of_date"] is True


def test_deals_off_fails_closed(client, db, make_user, monkeypatch):
    from agora.core.release_gate import FeatureUnavailable
    from agora.modules.escrow import api as escrow_api

    def off(*a, **k):
        raise FeatureUnavailable("escrow")

    monkeypatch.setattr(escrow_api, "deal_status", off)
    a = make_user()
    rid = _call(client, "POST", a, "check", {"item_id": _title(db, a, "M")})["report_id"]
    _call(client, "POST", a, f"reports/{rid}/attach", {"deal_id": "d1"}, 409)


def test_bad_input_disputed_item_and_rate_limit(client, db, make_user, monkeypatch):
    from agora.modules.cleantitle import router

    a, b = make_user(), make_user()
    model = _title(db, a, "M", contributor_ids=[b.id])
    for bad in ({"purpose": "world domination"}, {"on": "tomorrow"}, {"on": "2026-99-99"}):
        _call(client, "POST", a, "check", {"item_id": model, **bad}, 422)
    ip.dispute_title(db, model, b.id, "mine")
    db.commit()
    r = _call(client, "POST", a, "check", {"item_id": model})
    assert "item_disputed" in {f["code"] for f in r["findings"]} and r["status"] == "conflicts"
    monkeypatch.setattr(router, "CHECKS_PER_HOUR", 1)
    _call(client, "POST", a, "check", {"item_id": model}, 429)


def test_very_wide_graph_says_it_was_cut(db, make_user, monkeypatch):
    from agora.modules.cleantitle import service

    monkeypatch.setattr(service, "MAX_NODES", 3)
    u = make_user()
    model = _title(db, u, "M")
    for i in range(5):
        ip.add_derived_from(db, model, u.id, parent_item_id=_title(db, u, f"S{i}"))
    assert "node_limit_reached" in {f["code"] for f in api.check(db, model, "research")["findings"]}

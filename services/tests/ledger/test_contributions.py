"""Contributions over HTTP: checking, changing one's mind, correcting, taking back, credit files, leaving Agora."""
from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from datetime import timedelta

import pytest

from agora.core import events, groups
from agora.core.ids import utcnow
from agora.modules.ledger import api
from agora.modules.notifications.models import NotificationItem
from tests.conftest import auth


@pytest.fixture
def lab(db, make_user):
    a, b, c = make_user("Ada <A&B>"), make_user("Bo"), make_user("Cy")
    g = groups.create_group(db, "Lab", a.id, [b.id, c.id])
    db.commit()
    return a, b, c, g


def _log(client, who, g, status=201, **kw):
    r = client.post("/v1/ledger/contributions", headers=auth(who),
                    json={"group_id": g.id, "subject_id": "Paper 1/2", "kind": "code", "description": "pipeline", **kw})
    assert r.status_code == status, r.text
    return r.json()


def _review(client, who, cid, verdict, status=201, note=""):
    r = client.post(f"/v1/ledger/contributions/{cid}/review", headers=auth(who), json={"verdict": verdict, "note": note})
    assert r.status_code == status, r.text


def _list(client, who, g, q=""):
    r = client.get(f"/v1/ledger/groups/{g.id}/contributions{q}", headers=auth(who))
    assert r.status_code == 200, r.text
    return r.json()


def _kinds(db, user):
    db.expire_all()
    return [n.kind for n in db.query(NotificationItem).filter_by(user_id=user.id) if n.kind.startswith("ledger")]


def test_dispute_settle_correct_retract(client, db, lab):
    a, b, c, g = lab
    e = _log(client, a, g)
    assert e["mine"] and e["status"] == "unconfirmed" and e["name"] == "Ada <A&B>"
    _review(client, a, e["id"], "confirm", 400)
    _review(client, b, e["id"], "maybe", 400)
    _review(client, b, e["id"], "dispute", note="I wrote half")
    _review(client, b, e["id"], "dispute", 409)
    assert _kinds(db, a) == ["ledger.contribution_disputed"]
    row = _list(client, a, g)[0]
    assert row["status"] == "disputed" and row["reviews"][0]["note"] == "I wrote half" and row["reviews"][0]["name"] == "Bo"
    _review(client, b, e["id"], "confirm")  # settled: the same person changes their answer
    row = _list(client, b, g)[0]
    assert row["status"] == "confirmed" and row["my_verdict"] == "confirm" and row["disputes"] == 0
    new = _log(client, a, g, description="pipeline, first half", corrects_id=e["id"])
    assert _kinds(db, b) == ["ledger.contribution_corrected"]
    rows = {r["id"]: r for r in _list(client, a, g)}
    assert rows[e["id"]]["status"] == "superseded" and rows[e["id"]]["corrected_by"] == new["id"]
    _log(client, a, g, corrects_id=e["id"], status=409)  # a correction of the old one would fork the history
    _log(client, b, g, corrects_id=new["id"], status=400)
    _log(client, a, g, corrects_id="nope", status=404)
    _review(client, c, e["id"], "confirm", 409)
    for who, code in ((b, 403), (a, 200), (a, 409)):
        r = client.post(f"/v1/ledger/contributions/{new['id']}/retract", headers=auth(who), json={"note": "Bo did it"})
        assert r.status_code == code
    row = next(r for r in _list(client, a, g) if r["id"] == new["id"])
    assert row["retracted"] and row["status"] == "superseded"
    assert api.credit_statement(db, g.id, "Paper 1/2")["authors"] == []


def test_input_rules(client, lab):
    a, _b, _c, g = lab
    for bad in ({"links": ["javascript:alert(1)"]}, {"links": ["data:text/html,x"]}, {"links": ["https://"]}, {"links": ["https://[x"]},
                {"links": [f"https://e.org/{i}" for i in range(21)]}, {"kind": "magic"}, {"subject_id": "  "},
                {"date": (utcnow() + timedelta(days=3)).date().isoformat()}, {"credit_roles": ["Boss"]}):
        _log(client, a, g, status=400, **bad)
    assert _log(client, a, g, links=[" https://example.org/x "])["links"] == ["https://example.org/x"]


def test_permissions_and_existence(client, db, lab, make_user):
    a, _b, _c, g = lab
    out, bot = make_user("Out"), make_user("Bot", is_agent=True)
    g.ai_policy = "read"
    groups.add_member(db, g.id, bot.id)
    db.commit()
    cid = _log(client, a, g)["id"]
    for path in ("contributions", "summary", "subjects", "credit?subject_id=p", "credit-export?subject_id=p", "credit-mapping", "credit/p"):
        assert client.get(f"/v1/ledger/groups/{g.id}/{path}", headers=auth(out)).status_code == 403
    for action, body in (("review", {"verdict": "confirm"}), ("retract", {})):
        texts = {client.post(f"/v1/ledger/contributions/{i}/{action}", headers=auth(out), json=body).text for i in (cid, "nope")}
        assert len(texts) == 1 and "not found" in texts.pop()
        assert client.post(f"/v1/ledger/contributions/{cid}/{action}", headers=auth(bot), json=body).status_code == 403
    _log(client, bot, g, status=403)
    groups.remove_member(db, g.id, a.id)
    db.commit()
    assert client.post(f"/v1/ledger/contributions/{cid}/retract", headers=auth(a), json={}).status_code == 404


def test_subjects_summary_order_and_pages(client, lab):
    a, b, _c, g = lab
    _log(client, a, g, date="2026-01-01")
    e = _log(client, b, g, subject_id="Dataset", kind="data", date="2026-02-01")
    _review(client, a, e["id"], "confirm")
    subs = client.get(f"/v1/ledger/groups/{g.id}/subjects", headers=auth(a)).json()
    assert [(s["label"], s["entries"], s["unconfirmed"]) for s in subs] == [("Dataset", 1, 0), ("Paper 1/2", 1, 1)]
    assert [r["kind"] for r in _list(client, a, g, "?order=newest&limit=1")] == ["data"]
    assert [r["kind"] for r in _list(client, a, g, "?limit=1&offset=1")] == ["data"]
    s = client.get(f"/v1/ledger/groups/{g.id}/summary", headers=auth(a)).json()
    assert s["entries"] == 2 and s["unconfirmed"] == 1 and s["people"][b.id] == "Bo"


def test_credit_files(client, lab):
    a, b, _c, g = lab
    _log(client, a, g)
    _log(client, b, g, kind="writing")
    q = {"subject_id": "Paper 1/2"}
    st = client.get(f"/v1/ledger/groups/{g.id}/credit", params=q, headers=auth(a)).json()
    assert len(st["authors"]) == 2 and st["unconfirmed"] == 2
    assert client.get(f"/v1/ledger/groups/{g.id}/credit/Paper 1/2", headers=auth(a)).json() == st

    def file(fmt):
        r = client.get(f"/v1/ledger/groups/{g.id}/credit-export", params={**q, "format": fmt}, headers=auth(a))
        assert r.status_code == 200, r.text
        assert a.id not in r.text
        return r.json()

    root = ET.fromstring(file("jats")["content"].split("\n", 1)[1])
    assert file("jats")["filename"] == "credit-Paper-1-2.xml"
    assert sorted(x.text or "" for x in root.iter("string-name")) == ["Ada <A&B>", "Bo"]
    role = next(r for r in root.iter("role") if "draft" in (r.text or ""))
    assert role.attrib["vocab-term-identifier"] == "https://credit.niso.org/contributor-roles/writing-original-draft/"
    assert "Bo: Writing \u2013 original draft." in file("text")["content"] and "2 unconfirmed" in file("text")["content"]
    assert json.loads(file("json")["content"])["roles"]["Software"] == ["Ada <A&B>"]
    assert client.get(f"/v1/ledger/groups/{g.id}/credit-export", params={**q, "format": "exe"}, headers=auth(a)).status_code == 422


def test_group_mapping(client, lab):
    a, b, _c, g = lab
    url = f"/v1/ledger/groups/{g.id}/credit-mapping"
    assert client.get(url, headers=auth(b)).json()["can_edit"] is False
    assert client.put(f"{url}/code", headers=auth(b), json={"roles": ["Software"]}).status_code == 403
    r = client.put(f"{url}/code", headers=auth(a), json={"roles": ["Validation", "Software", "Software"]})
    assert r.json()["mapping"]["code"] == ["Software", "Validation"]
    assert client.put(f"{url}/code", headers=auth(a), json={"roles": ["Boss"]}).status_code == 400


def test_delete_and_export(client, db, lab):
    a, b, _c, g = lab
    mine = _log(client, a, g, links=["https://example.org/me"], description="my secret text")
    other = _log(client, b, g)
    _review(client, a, other["id"], "dispute", note="personal note")
    out = api.export_user_data(db, a.id)
    assert out["contributions"][0]["links"] == ["https://example.org/me"] and out["reviews"][0]["note"] == "personal note"
    a.status = "deleted"
    events.publish(db, "user.deleted", {"user_id": a.id})
    db.commit()
    text = json.dumps(_list(client, b, g))
    assert "secret" not in text and "personal note" not in text and "example.org" not in text and "Ada" not in text
    row = next(r for r in _list(client, b, g) if r["id"] == mine["id"])
    assert row["kind"] == "code" and row["name"] == "Former member"

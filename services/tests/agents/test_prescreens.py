"""Pre-screening: verdicts, history by name, who is told what, and who may be asked at all."""
from __future__ import annotations

from datetime import timedelta

import pytest

from agora.core.ids import utcnow
from agora.modules.agents import prescreens
from agora.modules.agents.models import Prescreen
from agora.modules.notifications.models import NotificationItem
from tests.agents.world import agents_of, group, opt_in, share_profile
from tests.conftest import auth


@pytest.mark.parametrize(("text", "want"), [
    ("Verdict: worth it - shared methods", True), ("**Verdict: not worth it**, no overlap", False), ("Verdict: not now. It is worth it later", False),
    ("Verdict - Worth it!", True), ("I think this is worth it", None), ("", None)])
def test_verdict(text, want):
    assert prescreens.verdict(text) is want


def _pair(db, make_user):
    a, b = make_user("Ann"), make_user("Bob")
    group(db, a, b)
    agents_of(db, a, b)
    return a, b


def test_history_by_name_and_private_reports(client, db, make_user, fake_llm, monkeypatch):
    a, b = _pair(db, make_user)
    share_profile(monkeypatch, {a.id: {"goals": "ANN-GOAL"}, b.id: {"goals": "BOB-GOAL"}})
    fake_llm.responses += ["t1", "t2", "t3", "t4", "Verdict: worth it. FOR-ANN", "Verdict: not now. FOR-BOB"]
    r = client.post("/v1/agents/prescreen", json={"other_user_id": b.id}, headers=auth(a)).json()
    assert r["with_name"] == "Bob" and [t["speaker"] for t in r["turns"]] == ["mine", "theirs", "mine", "theirs"]
    (mine,), (theirs,) = (client.get("/v1/agents/prescreens", headers=auth(u)).json() for u in (a, b))
    assert mine["report"]["worth_it"] is True and mine["started_by_me"] and "FOR-BOB" not in str(mine)
    assert theirs["report"]["worth_it"] is False and theirs["with_name"] == "Ann" and "FOR-ANN" not in str(theirs)
    # Each agent was given its own owner's profile only.
    for call, own, other in ((fake_llm.calls[4], "ANN-GOAL", "BOB-GOAL"), (fake_llm.calls[5], "BOB-GOAL", "ANN-GOAL")):
        assert own in call["messages"][0]["content"] and other not in call["messages"][0]["content"]
    data = {n.user_id: n.data for n in db.query(NotificationItem).filter_by(kind="agents.prescreen")}
    assert data[a.id]["prescreen_id"] == data[b.id]["prescreen_id"] == r["id"]


def test_the_same_refusal_whatever_the_reason(client, db, make_user):
    a, b = _pair(db, make_user)
    opt_in(db, b, allow_prescreen=False)
    c = make_user("Cid")
    seen = [client.post("/v1/agents/prescreen", json={"other_user_id": u.id}, headers=auth(a)) for u in (b, c)]
    opt_in(db, b, allow_prescreen=True)
    client.post(f"/v1/moderation/blocks/{a.id}", headers=auth(b))
    seen.append(client.post("/v1/agents/prescreen", json={"other_user_id": b.id}, headers=auth(a)))
    assert {r.status_code for r in seen} == {403} and len({r.text for r in seen}) == 1


def test_asking_twice_does_not_pay_twice_and_a_dead_run_says_so(client, db, make_user, fake_llm):
    a, b = _pair(db, make_user)
    row = Prescreen(user_a=a.id, user_b=b.id, turns=[], report_a={}, report_b={}, status="running")
    db.add(row)
    db.commit()
    r = client.post("/v1/agents/prescreen", json={"other_user_id": b.id}, headers=auth(a)).json()
    assert r["id"] == row.id and r["status"] == "running" and fake_llm.calls == []
    row.created_at = utcnow() - timedelta(hours=1)
    db.commit()
    r = client.get(f"/v1/agents/prescreen/{row.id}", headers=auth(a)).json()
    assert r["status"] == "failed" and "try again" in r["error"]

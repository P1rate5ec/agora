"""A member reads and deletes what assistants remember of them, and only of them."""
from __future__ import annotations

from sqlalchemy import select

from agora.core import groups
from agora.modules.agents.models import AgentMemory
from tests.agents.world import group
from tests.conftest import auth

URL = "/v1/agents/memory"


def _ask(client, g, who, text):
    r = client.post(f"/v1/agents/groups/{g.id}/ask", json={"text": text, "topic": "methods"}, headers=auth(who))
    assert r.status_code == 200, r.text


def test_read_clear_one_clear_all(client, db, make_user, fake_llm):
    ann, bob = make_user("Ann"), make_user("Bob")
    g1, g2 = group(db, ann, bob, with_assistant=True), group(db, ann, bob, name="Physics", with_assistant=True)
    _ask(client, g1, ann, "What about my secret plan?")
    _ask(client, g2, ann, "Second question")
    _ask(client, g1, bob, "Bob asks")
    mine = client.get(URL, headers=auth(ann)).json()
    assert {m["group_name"] for m in mine} == {"Bio group", "Physics"} and all(m["private"] and m["kept_until"] > m["updated_at"] for m in mine)
    first = next(m for m in mine if m["group_name"] == "Bio group")
    assert first["turns"][0] == {"who": "you", "text": "What about my secret plan?"} and first["turns"][1]["who"] == "assistant"
    assert not first["turns"][1]["text"].startswith("[answer]") and "Bob asks" not in str(mine) and g1.id not in str(mine)

    bobs = client.get(URL, headers=auth(bob)).json()[0]["id"]
    assert client.delete(f"{URL}/{bobs}", headers=auth(ann)).status_code == 404
    assert client.delete(f"{URL}/{first['id']}", headers=auth(ann)).status_code == 204
    assert client.delete(f"{URL}/{first['id']}", headers=auth(ann)).status_code == 404
    fake_llm.calls.clear()
    _ask(client, g1, ann, "Again")
    assert "secret plan" not in str(fake_llm.calls)  # really gone from what the model gets
    assert client.delete(URL, headers=auth(ann)).json() == {"cleared": 2}
    assert client.get(URL, headers=auth(ann)).json() == [] and len(client.get(URL, headers=auth(bob)).json()) == 1
    log = client.get("/v1/agents/audit", headers=auth(ann)).json()
    assert log[0]["action_label"] == "What assistants remembered was deleted"


def test_older_turns_group_left_and_agents(client, db, make_user, fake_llm):
    ann, bob = make_user("Ann"), make_user("Bob")
    g = group(db, bob, ann, with_assistant=True)
    for i in range(6):  # twelve turns: the oldest two are folded
        db.expire_all()
        from agora.modules.agents import assistant

        assistant.run_command(db, g.id, f"question {i}", ann.id, None)
        from agora.modules.agents.models import RateHit

        db.query(RateHit).delete()
        db.commit()
    groups.remove_member(db, g.id, ann.id)
    db.commit()
    m = client.get(URL, headers=auth(ann)).json()[0]
    assert m["group_name"] == "A group you left" and m["earlier"].startswith("You: question 0 | Assistant: ")
    assert client.get(URL, headers=auth(make_user(is_agent=True))).status_code == 403
    assert db.scalar(select(AgentMemory.scope)).endswith(ann.id)

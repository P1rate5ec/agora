"""Small helpers for the agents tests: groups with a channel, members with AI on, personal agents."""
from __future__ import annotations

from agora.core import groups
from agora.core.sideeffects import drain
from agora.modules.agents import assistant, personal
from agora.modules.agents import runtime as rt


def opt_in(db, *users, **settings):
    for u in users:
        row = rt.get_settings_row(db, u.id)
        row.ai_opt_in = True
        for k, v in settings.items():
            setattr(row, k, v)
    db.commit()


def group(db, owner, *members, policy="post", name="Bio group", with_assistant=False):
    g = groups.create_group(db, name, owner.id, [m.id for m in members], ai_policy=policy)
    drain(db)
    if with_assistant:
        assistant.set_assistant(db, g.id, owner.id, True)
        drain(db)
    db.commit()
    return g


def agents_of(db, *users):
    opt_in(db, *users)
    out = [personal.create_personal(db, u.id) for u in users]
    db.commit()
    return out


def share_profile(monkeypatch, profiles: dict):
    """`profiles`: user_id -> what the profile module lets AI use."""
    from agora.modules.profile import api as profile_api

    monkeypatch.setattr(profile_api, "agent_profile", lambda db, uid: {"user_id": uid, **profiles.get(uid, {})})


def prompts(fake_llm) -> str:
    return "\n".join(m["content"] for c in fake_llm.calls for m in c["messages"])


class FailingLLM:
    """Raises `exc`, or returns `result`, on every call."""

    def __init__(self, exc=None, result=None):
        self.exc, self.result, self.calls = exc, result, 0

    def complete(self, system, messages, max_tokens=1024, tier="standard"):
        self.calls += 1
        if self.exc is not None:
            raise self.exc
        return self.result

"""Throwaway API for web/e2e/hidden-ai.local.mjs (started by scripts/hidden_ai.sh; never for a real server).

The real app on a SQLite file with every module on, dev sign-in, the in-memory chat fake and a scripted AI, plus a few
`/_harness/*` routes the walk needs because there is no chat app to type in: post a chat message, read what was posted,
read what the AI was sent. Third-party bot deliveries to https://bot.example.org are handed to a local receiver
(AGORA_WALK_RECEIVER), so the real signing and delivery code runs; https://down.example.org refuses the connection.
The product code is unchanged: there is no setting that lets a real server deliver to a private address.
"""
from __future__ import annotations

import os
import sys
import time

import httpx
import uvicorn

from agora.core import events
from agora.core.bridge import FakeChatBridge, get_chat_bridge, set_bridges
from agora.core.db import init_db, session_factory
from agora.core.llm import FakeLLM, set_llm
from agora.core.models import Group, User
from agora.main import create_app

PEOPLE = {"u_ada": "Ada Moreno", "u_bea": "Bea Tanaka", "u_cal": "Cal Okonkwo", "u_admin": "Sam Staff"}


def answer(system: str, messages: list[dict[str, str]]) -> str:
    """Plausible, fixed text so screens read like the real thing. Never echoes what it was given."""
    last = messages[-1]["content"] if messages else ""
    if "Verdict: worth it" in last:
        return "Verdict: worth it. You both study soil fungi, and their field data would test your drought model."
    if "quiz" in last.lower():
        return "1. What limits water uptake in dry soil?\n2. Name one fungal partner.\n3. What would you measure first?"
    return ("Here is a short draft. We saw a drought response in the fungal networks; before comparing plots, "
            "check the units and state the sample size.")


def forward(request: httpx.Request) -> httpx.Response:
    host = request.headers.get("host", "").split(":")[0]
    if host != "bot.example.org":
        raise httpx.ConnectError("refused", request=request)
    with httpx.Client(trust_env=False, timeout=5) as c:
        r = c.post(os.environ["AGORA_WALK_RECEIVER"] + request.url.path, content=request.content,
                   headers={k: v for k, v in request.headers.items() if k.lower() != "host"})
    return httpx.Response(r.status_code, content=r.content, headers={"content-type": "application/json"})


class WalkChat(FakeChatBridge):
    """The test fake numbers its messages 1, 2, 3; AI only reads messages dated after a group allowed it."""

    def _append(self, cid, topic, content, sender):
        mid = super()._append(cid, topic, content, sender)
        self.messages[cid][-1]["timestamp"] = time.time()
        return mid


def seed() -> None:
    from agora.modules.integrations.models import IntegrationWork

    init_db()
    with session_factory()() as db:
        for uid, name in PEOPLE.items():
            if db.get(User, uid) is None:
                db.add(User(id=uid, keycloak_sub=uid, display_name=name, email=f"{uid}@example.org",
                            zulip_user_id=f"z_{uid}", adult_confirmed=True, age_checked=True,
                            is_admin=uid == "u_admin"))
        # Writing a signed skill needs confirmed work in a field.
        db.add(IntegrationWork(user_id="u_ada", source="orcid", external_id="w1", doi="10.5555/walk.1",
                               title="Drought response of soil fungal networks", year=2025, unverified=False,
                               topics=[{"name": "soil fungi", "field": "Ecology"}]))
        db.commit()


def harness(app) -> None:
    llm = _llm

    def chat_message(payload: dict) -> dict:
        """What the chat engine does when a member writes: the message is in the channel, and Agora is told."""
        with session_factory()() as db:
            group, user = db.get(Group, payload["group_id"]), db.get(User, payload["user_id"])
            get_chat_bridge().send_as_user(user.zulip_user_id, group.zulip_channel_id, payload["text"], payload.get("topic"))
            events.publish(db, "chat.message", payload)
            db.commit()
        return {"ok": True}

    def posted() -> list[dict]:
        chat = get_chat_bridge()
        return [{"conversation": cid, "text": m.get("content"), "sender": m.get("sender_id"), "topic": m.get("topic")}
                for cid, rows in chat.messages.items() for m in rows]

    def ai_calls() -> list[dict]:
        return [{"system": c["system"], "messages": c["messages"]} for c in llm.calls]

    app.add_api_route("/_harness/chat", chat_message, methods=["POST"])
    app.add_api_route("/_harness/chat", posted, methods=["GET"])
    app.add_api_route("/_harness/ai", ai_calls, methods=["GET"])


_llm = FakeLLM(responder=answer)


def main() -> None:
    if os.environ.get("AGORA_ENV", "dev") == "production":
        sys.exit("this server is for the local walk only")
    set_llm(_llm)
    set_bridges(chat=WalkChat())
    seed()
    app = create_app()
    from agora.modules.bots import webhook

    webhook.set_webhook_client(webhook.HttpWebhookClient(resolver=lambda host: ["93.184.216.34"],
                                                         transport=httpx.MockTransport(forward)))
    harness(app)
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ["AGORA_WALK_API_PORT"]), log_level="warning")


if __name__ == "__main__":
    main()

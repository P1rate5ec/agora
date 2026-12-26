"""App-store rule: a payment that unlocks something in Agora starts on the website, never inside the phone app.

`client_of` says where a request comes from: the `X-Agora-Client` header when it is sent, else the phone app's own
User-Agent (app versions from before the header). Ledger work that opens no payment is not affected."""
from __future__ import annotations

from fastapi import Header

from agora.core.errors import Forbidden

PHONE = frozenset({"ios", "android", "mobile"})
PHONE_AGENT = "zulipflutter"  # the phone app's User-Agent (mobile/lib/api/core.dart)
MESSAGE = "Payments are made on the Agora website. Open this page in a browser to pay."


def client_of(x_agora_client: str | None = Header(None, max_length=40),
              user_agent: str | None = Header(None, max_length=1000, include_in_schema=False)) -> str:
    """FastAPI dependency: "ios" | "android" | "mobile" for the phone app, else "web"."""
    said = (x_agora_client or "").strip().lower()
    if said in PHONE:
        return said
    return "mobile" if (user_agent or "").lower().startswith(PHONE_AGENT) else said or "web"


def check(client: str) -> None:
    if client.lower() in PHONE:
        raise Forbidden(MESSAGE)


def web_only(x_agora_client: str | None = Header(None, max_length=40),
             user_agent: str | None = Header(None, max_length=1000, include_in_schema=False)) -> None:
    """FastAPI dependency of routes that open a payment page."""
    check(client_of(x_agora_client, user_agent))

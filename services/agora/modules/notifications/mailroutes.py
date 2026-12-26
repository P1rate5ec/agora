"""Routes that mail programs and the mail provider call, not the app: one-click unsubscribe, bounces and complaints."""
from __future__ import annotations

import base64
import hmac
from html import escape
from typing import Any

from fastapi import APIRouter, Depends, Form, Header, HTTPException, Query
from fastapi.responses import HTMLResponse, PlainTextResponse, Response
from sqlalchemy.orm import Session

from agora import mailhtml
from agora.core.db import get_db
from agora.core.meetings import web_url
from agora.core.models import User

from . import mail, service, suppression

router = APIRouter()
DB = Depends(get_db)
UNSUB_Q = Query(min_length=3, max_length=300)
# The page may style itself and send its one form back here; nothing else (core/http.py forbids everything by default).
_PAGE_CSP = "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"

_TEXT = {
    "en": {"title": "Unsubscribe", "ask": "Stop Agora’s e-mail notices and digests?", "yes": "Unsubscribe",
           "keep": "Choose what you get instead",
           "always": "Security notices about your own account are always sent.",
           "bad": "This unsubscribe link is not valid. You can change e-mail settings in Agora under Settings > "
                  "Notifications.",
           "done": "You are unsubscribed from Agora e-mail (notices and digests). Security notices about your own "
                   "account are still sent. You can turn e-mail back on in Settings > Notifications."},
    "fr": {"title": "Se désabonner", "ask": "Arrêter les avis et les résumés d’Agora par courriel ?",
           "yes": "Se désabonner", "keep": "Choisir plutôt ce que vous recevez",
           "always": "Les avis de sécurité sur votre compte sont toujours envoyés.",
           "bad": "Ce lien de désabonnement n’est pas valide. Vous pouvez changer les courriels dans Agora sous "
                  "Réglages > Notifications.",
           "done": "Vous êtes désabonné des courriels d’Agora (avis et résumés). Les avis de sécurité sur votre compte "
                   "sont toujours envoyés. Vous pouvez réactiver les courriels dans Réglages > Notifications."},
}


def _html(lang: str, words: str, form: str = "", status: int = 200) -> HTMLResponse:
    t = _TEXT[lang]
    settings = f"{web_url()}/settings/notifications"
    return HTMLResponse(mailhtml.page(t["title"], words, lang, form, (settings, t["keep"] if form else "Agora")), status,
                        {"Content-Security-Policy": _PAGE_CSP, "Cache-Control": "no-store", "X-Robots-Tag": "noindex"})


def _member(token: str, db: Session) -> str | None:
    user_id = mail.user_from_token(token)
    return user_id if user_id is not None and db.get(User, user_id) is not None else None


def _lang(db: Session, user_id: str) -> str:
    return "fr" if service.get_prefs(db, user_id).language == "fr" else "en"


@router.get("/unsubscribe", response_class=HTMLResponse)
def unsubscribe_get(token: str = UNSUB_Q, db: Session = DB):
    """The link in the footer: asks once. It changes nothing by itself: mail scanners open every link in a message."""
    user_id = _member(token, db)
    if user_id is None:
        return _html("en", _TEXT["en"]["bad"], status=400)
    lang = _lang(db, user_id)
    t = _TEXT[lang]
    form = (f'<form method="post" action="?token={escape(token, quote=True)}"><input type="hidden" name="page" value="1">'
            f'<button class="btn btn-a" type="submit">{escape(t["yes"])}</button></form>')
    return _html(lang, f"{t['ask']}\n\n{t['always']}", form)


@router.post("/unsubscribe", response_class=PlainTextResponse)
def unsubscribe_post(token: str = UNSUB_Q, page: str = Form(""), db: Session = DB) -> Response:
    """RFC 8058 one-click (mail programs POST "List-Unsubscribe=One-Click"), and the button on the page above."""
    user_id = _member(token, db)
    if user_id is None:
        words, lang, status = _TEXT["en"]["bad"], "en", 400
    else:
        lang, status = _lang(db, user_id), 200
        service.unsubscribe(db, user_id)
        words = _TEXT[lang]["done"]
    return _html(lang, words, status=status) if page == "1" else PlainTextResponse(words, status_code=status)


# ---- bounces and complaints -----------------------------------------------------------------------------------

# What providers call the two things that count, lower case without separators. Everything else (delivered, opened, a
# mailbox that is full for now) is ignored.
_REASONS = {
    **dict.fromkeys(("bounce", "bounced", "hardbounce", "permanentfailure", "invalidemail"), suppression.BOUNCE),
    **dict.fromkeys(("complaint", "complained", "spam", "spamcomplaint", "spamreport"), suppression.COMPLAINT),
}
_TYPE_KEYS = ("type", "event", "Type", "RecordType")
_ADDRESS_KEYS = ("email", "recipient", "Email")
MAX_EVENTS = 1000


def _secret_ok(authorization: str | None, x_secret: str | None) -> bool:
    secret = suppression.events_secret()
    if not secret:
        raise HTTPException(503, "mail events are not configured")
    given = [x_secret or ""]
    if authorization and authorization.lower().startswith("basic "):
        try:
            given.append(base64.b64decode(authorization[6:]).decode().split(":", 1)[-1])
        except ValueError:
            return False
    return any(hmac.compare_digest(g.encode(), secret.encode()) for g in given if g)


def _first(event: dict[str, Any], keys: tuple[str, ...]) -> str:
    return next((v for k in keys if isinstance(v := event.get(k), str) and v), "")


@router.post("/mail-events")
def mail_events(payload: dict[str, Any] | list[Any], authorization: str | None = Header(default=None),
                x_agora_mail_secret: str | None = Header(default=None), db: Session = DB) -> dict[str, int]:
    """The mail provider tells us what happened to messages. One event, a list, or {"events": [...]}; an event is
    {"type": "bounce" | "complaint", "email": "..."} (the usual provider names for both are understood; "permanent":
    false marks a bounce that will pass and is ignored). Secret: AGORA_MAIL_EVENTS_SECRET, as the header
    X-Agora-Mail-Secret or the password of HTTP basic auth, never in the address. The answer says nothing about who is
    a member."""
    if not _secret_ok(authorization, x_agora_mail_secret):
        raise HTTPException(401, "bad mail events secret")
    events = payload if isinstance(payload, list) else payload.get("events", [payload])
    used = 0
    for e in (events if isinstance(events, list) else [])[:MAX_EVENTS]:
        if not isinstance(e, dict) or e.get("permanent") is False:
            continue
        reason = _REASONS.get("".join(c for c in _first(e, _TYPE_KEYS).lower() if c.isalnum()))
        address = _first(e, _ADDRESS_KEYS)
        if reason and 3 <= len(address) <= 320:
            suppression.record(db, address, reason)
            used += 1
    return {"used": used}

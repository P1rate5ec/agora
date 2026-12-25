"""E-mail at once for the few things a member would not want to miss (one mail, content-light, never twice).

Kinds: `EMAIL_KINDS` only. `service.deliver` records a notice (ids only); one outbox row per member (kind "notice") waits
`HOLD` so a burst becomes one mail and a member who is in the app sees it there first. When the row's turn comes the mail
is written from the notices that still count:
- the member did not read the item, did not open their notifications list since, and did not answer the request;
- e-mail is still on for the kind, they did not unsubscribe or pause; quiet hours move the mail to their end;
- the contact rule still holds (sendcheck.drop_reason: a block, a ban or a switched-off module drops the notice).
At most one such mail per `GAP`. The mail says who (the name the recipient may see) and what kind of thing: never the
note, message text, a group's name or anything else a member wrote. The subject names nobody (it shows on lock screens).

Whether members who never chose get these mails is AGORA_NOTIFY_EMAIL_DEFAULT (ships off; the owner decides)."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from agora.core.meetings import web_url
from agora.core.models import User

from .models import EmailNotice, EmailOutbox, NotificationItem, NotificationPreference

KIND = "notice"  # EmailOutbox.kind of these mails
EMAIL_KINDS = ("connect_request", "request_accepted", "group_invite", "group_join_approved", "group_interview",
               "group_interview_decision", "matching.new_fit",
               # If We Vanish: a missed one of these can lead to a release (or a release nobody uses).
               "ifwevanish.check_in", "ifwevanish.release_started", "ifwevanish.decide", "ifwevanish.released",
               "ifwevanish.needs_care")
HOLD = timedelta(minutes=10)
GAP = timedelta(hours=3)
STALE = timedelta(days=3)  # older than this it is no longer news (a long relay outage, a long quiet time)
MAX_LINES = 10
LANGS = ("en", "fr")

_LINES: dict[str, dict[str, str]] = {
    "en": {
        "connect_request": "{who} would like to connect with you.",
        "request_accepted": "You are now connected with {who}.",
        "group_invite": "{who} invited you to a group.",
        "group_join_approved": "Your request to join a group was approved.",
        "group_interview": "A group interview is open for you.",
        "group_interview_decision": "There is an answer about your group interview.",
        "matching.new_fit": "{n} new people fit your work. Open Discover to see your suggestions.",
        "ifwevanish.check_in": "A group you are in needs to check in, or its safekeeping deposit may be released.",
        "ifwevanish.release_started": "The release of a safekeeping deposit has started. Open Agora to stop it or follow it.",
        "ifwevanish.decide": "Your decision is needed on a safekeeping deposit.",
        "ifwevanish.released": "A safekeeping deposit you are named in has been released.",
        "ifwevanish.needs_care": "A safekeeping deposit needs attention: its set-up no longer works as planned.",
    },
    "fr": {
        "connect_request": "{who} aimerait entrer en contact avec vous.",
        "request_accepted": "Vous êtes maintenant en contact avec {who}.",
        "group_invite": "{who} vous invite dans un groupe.",
        "group_join_approved": "Votre demande pour rejoindre un groupe a été acceptée.",
        "group_interview": "Une entrevue de groupe est ouverte pour vous.",
        "group_interview_decision": "Il y a une réponse au sujet de votre entrevue de groupe.",
        "matching.new_fit": "{n} nouvelles personnes correspondent à vos travaux. Ouvrez Découvrir pour voir vos suggestions.",
        "ifwevanish.check_in": "Un de vos groupes doit confirmer sa présence, sinon son dépôt de sauvegarde pourrait être libéré.",
        "ifwevanish.release_started": "La libération d’un dépôt de sauvegarde a commencé. Ouvrez Agora pour l’arrêter ou la suivre.",
        "ifwevanish.decide": "Votre décision est attendue pour un dépôt de sauvegarde.",
        "ifwevanish.released": "Un dépôt de sauvegarde où vous êtes nommé a été libéré.",
        "ifwevanish.needs_care": "Un dépôt de sauvegarde demande votre attention : il ne fonctionne plus comme prévu.",
    },
}
_SUBJECTS: dict[str, dict[str, str]] = {
    "en": {
        "connect_request": "You have a new connect request on Agora",
        "request_accepted": "You have a new connection on Agora",
        "group_invite": "You have a group invitation on Agora",
        "group_join_approved": "Your request to join a group was approved",
        "group_interview": "A group interview is open for you on Agora",
        "group_interview_decision": "News about your group interview on Agora",
        "matching.new_fit": "New people on Agora fit your work",
        "ifwevanish.check_in": "A check-in is due on Agora",
        "ifwevanish.release_started": "A deposit release has started on Agora",
        "ifwevanish.decide": "Your decision is needed on Agora",
        "ifwevanish.released": "A deposit was released on Agora",
        "ifwevanish.needs_care": "A deposit needs attention on Agora",
        "many": "{n} new things for you on Agora",
    },
    "fr": {
        "connect_request": "Vous avez une nouvelle demande de contact sur Agora",
        "request_accepted": "Vous avez un nouveau contact sur Agora",
        "group_invite": "Vous avez une invitation à un groupe sur Agora",
        "group_join_approved": "Votre demande pour rejoindre un groupe a été acceptée",
        "group_interview": "Une entrevue de groupe est ouverte pour vous sur Agora",
        "group_interview_decision": "Des nouvelles de votre entrevue de groupe sur Agora",
        "matching.new_fit": "De nouvelles personnes sur Agora correspondent à vos travaux",
        "ifwevanish.check_in": "Une confirmation de présence est attendue sur Agora",
        "ifwevanish.release_started": "La libération d’un dépôt a commencé sur Agora",
        "ifwevanish.decide": "Votre décision est attendue sur Agora",
        "ifwevanish.released": "Un dépôt a été libéré sur Agora",
        "ifwevanish.needs_care": "Un dépôt demande votre attention sur Agora",
        "many": "{n} nouveautés pour vous sur Agora",
    },
}
_FRAME: dict[str, dict[str, str]] = {
    "en": {"hello": "Hello,", "someone": "Someone", "someone_obj": "someone", "more": "...and {n} more.",
           "open": "Open Agora: {url}", "about": "Agora: the free market of ideas",
           "change": "Choose what Agora e-mails you about in Settings > Notifications.",
           "stop": "Stop these e-mails with one click: {url}"},
    "fr": {"hello": "Bonjour,", "someone": "Quelqu’un", "someone_obj": "quelqu’un", "more": "...et {n} de plus.",
           "open": "Ouvrir Agora : {url}", "about": "Agora : le libre marché des idées",
           "change": "Choisissez ce qu’Agora vous envoie par courriel dans Réglages > Notifications.",
           "stop": "Arrêter ces courriels en un clic : {url}"},
}
_LINKLIKE = re.compile(r"://|www\.|@|\b[a-z0-9-]+\.[a-z]{2,}(?:/|\b)", re.IGNORECASE)


def email_default() -> bool:
    """AGORA_NOTIFY_EMAIL_DEFAULT: do members who never chose get these mails? Off unless set to on."""
    return os.environ.get("AGORA_NOTIFY_EMAIL_DEFAULT", "").strip().lower() in ("1", "true", "yes", "on")


def _aware(dt: datetime | None) -> datetime | None:
    from .mail import aware

    return aware(dt)


def wants_email(prefs: NotificationPreference | None, kind: str) -> bool:
    from .service import flags_for

    return kind in EMAIL_KINDS and not (prefs is not None and prefs.email_opt_out) and flags_for(prefs, kind)["email"]


def not_before(prefs: NotificationPreference | None, t: datetime) -> datetime:
    """The first moment at or after `t` that the throttle and the member's quiet hours allow."""
    from .service import quiet_until

    last = _aware(prefs.notice_last_sent_at) if prefs else None
    if last is not None:
        t = max(t, last + GAP)
    return quiet_until(t, prefs) or t


def record(db: Session, prefs: NotificationPreference, kind: str, item: NotificationItem | None,
           data: dict | None, now: datetime) -> EmailNotice | None:
    """Called by `service.deliver`. Queues nothing when the member would not get this mail now."""
    from .mail import queue
    from .sendcheck import subject_id
    from .service import paused_until

    if not wants_email(prefs, kind) or paused_until(prefs, now) is not None:
        return None
    user = db.get(User, prefs.user_id)
    if user is None or not user.email or user.is_agent or user.status != "active":
        return None
    row = EmailNotice(user_id=user.id, kind=kind, item_id=item.id if item else None,
                      actor_id=subject_id(kind, data), created_at=now)
    db.add(row)
    db.flush()
    waiting = db.scalar(select(EmailOutbox.id).where(EmailOutbox.user_id == user.id, EmailOutbox.kind == KIND,
                                                     EmailOutbox.status == "pending").limit(1))
    if waiting is None:  # the text is written when it is sent
        queue(db, user.id, KIND, "", "", not_before(prefs, now + HOLD))
    return row


# ---- when the row's turn comes ---------------------------------------------------------------

@dataclass
class Plan:
    """What to do with a member's notice mail now: send it (`subject`), wait (`wait_until`), or nothing is left."""

    subject: str = ""
    text: str = ""
    ids: list[str] = field(default_factory=list)
    wait_until: datetime | None = None


def _answered(db: Session, notice: EmailNotice, item: NotificationItem | None) -> bool:
    """The member already dealt with it in the app: a connect request or an invitation that is no longer open."""
    if notice.kind == "connect_request" and notice.actor_id:
        from agora.modules.requests import api as requests_api

        return not requests_api.has_pending(db, notice.user_id, notice.actor_id)
    invite_id = (item.data or {}).get("invite_id") if item is not None and notice.kind == "group_invite" else None
    if invite_id:
        from agora.modules.groups import api as groups_api

        return not groups_api.is_invite_pending(db, str(invite_id))
    return False


def _still_counts(db: Session, prefs: NotificationPreference | None, n: EmailNotice, now: datetime) -> bool:
    from .sendcheck import drop_reason

    created = _aware(n.created_at) or now
    seen = _aware(prefs.list_seen_at) if prefs else None
    if created < now - STALE or not wants_email(prefs, n.kind) or (seen is not None and seen >= created):
        return False
    item = None
    if n.item_id:
        item = db.get(NotificationItem, n.item_id, populate_existing=True)
        if item is None or item.read_at is not None:
            return False
    return not _answered(db, n, item) and drop_reason(db, n.user_id, n.kind, n.actor_id) is None


def plan(db: Session, user_id: str, now: datetime) -> Plan:
    from .service import paused_until

    prefs = db.scalar(select(NotificationPreference).where(NotificationPreference.user_id == user_id))
    waiting = list(db.scalars(select(EmailNotice).where(EmailNotice.user_id == user_id)
                              .order_by(EmailNotice.created_at, EmailNotice.id)))
    paused = paused_until(prefs, now) is not None
    keep = [] if paused else [n for n in waiting if _still_counts(db, prefs, n, now)]
    done(db, [n.id for n in waiting if n not in keep])
    if not keep:
        return Plan()
    when = not_before(prefs, now)
    if when > now:
        return Plan(wait_until=when)
    subject, text = compose(db, user_id, keep, prefs.language if prefs else None)
    return Plan(subject, text, [n.id for n in keep])


def done(db: Session, ids: list[str], sent_to: str | None = None, now: datetime | None = None) -> None:
    """Forget these notices. `sent_to`: they were mailed to that member at `now` (starts the throttle)."""
    if ids:
        db.execute(delete(EmailNotice).where(EmailNotice.id.in_(ids)).execution_options(synchronize_session="fetch"))
    if sent_to:
        from .service import get_prefs

        get_prefs(db, sent_to).notice_last_sent_at = now
    db.flush()


# ---- wording ---------------------------------------------------------------------------------

def shown_name(name: str | None) -> str:
    """A member's name on one line, or "" when it cannot be shown in a mail (a "name" that mail programs would turn
    into a link is not repeated under Agora's own sender)."""
    clean = " ".join("".join(c if c.isprintable() else " " for c in name or "").split())[:80]
    return "" if _LINKLIKE.search(clean) else clean


# When only the mail is on, no stored notification holds the number.
_UNCOUNTED = {"en": "New people fit your work. Open Discover to see your suggestions.",
        "ifwevanish.check_in": "A group you are in needs to check in, or its safekeeping deposit may be released.",
        "ifwevanish.release_started": "The release of a safekeeping deposit has started. Open Agora to stop it or follow it.",
        "ifwevanish.decide": "Your decision is needed on a safekeeping deposit.",
        "ifwevanish.released": "A safekeeping deposit you are named in has been released.",
        "ifwevanish.needs_care": "A safekeeping deposit needs attention: its set-up no longer works as planned.",
              "fr": "De nouvelles personnes correspondent à vos travaux. Ouvrez Découvrir pour voir vos suggestions."}


def _counts(db: Session, notices: list[EmailNotice]) -> dict[str, int]:
    """{notice id: the number its notification holds} (only "new people fit your work" has one)."""
    ids = {n.item_id: n.id for n in notices if n.kind == "matching.new_fit" and n.item_id}
    rows = db.scalars(select(NotificationItem).where(NotificationItem.id.in_(ids))) if ids else ()
    return {ids[i.id]: c for i in rows if isinstance(c := (i.data or {}).get("count"), int)}


def _line(lang: str, n: EmailNotice, names: dict[str, str], counts: dict[str, int]) -> str:
    if n.kind == "matching.new_fit" and n.id not in counts:
        return _UNCOUNTED[lang]
    fallback = _FRAME[lang]["someone_obj" if n.kind == "request_accepted" else "someone"]
    return _LINES[lang][n.kind].format(who=shown_name(names.get(n.actor_id or "")) or fallback, n=counts.get(n.id))


def _section(lang: str, notices: list[EmailNotice], names: dict[str, str], counts: dict[str, int]) -> list[str]:
    f = _FRAME[lang]
    lines = [f["hello"], ""]
    lines += ["- " + _line(lang, n, names, counts) for n in notices[:MAX_LINES]]
    if len(notices) > MAX_LINES:
        lines.append(f["more"].format(n=len(notices) - MAX_LINES))
    return [*lines, "", f["open"].format(url=f"{web_url()}/notifications")]


def compose(db: Session, user_id: str, notices: list[EmailNotice], language: str | None) -> tuple[str, str]:
    """(subject, text) in the member's language; both languages when they never said which."""
    from .mail import unsubscribe_url

    langs = (language,) if language in LANGS else LANGS
    names: dict[str, str] = {}
    if actors := {n.actor_id for n in notices if n.actor_id and n.actor_id != user_id}:
        try:
            from agora.modules.profile.api import visible_names

            names = dict(visible_names(db, actors, user_id))
        except Exception:  # noqa: BLE001 - fail closed: "Someone" rather than a name the recipient may not see
            names = {}
    key = notices[0].kind if len(notices) == 1 else "many"
    subject = " / ".join(_SUBJECTS[lg][key].format(n=len(notices)) for lg in langs)
    body: list[str] = []
    counts = _counts(db, notices)
    for lg in langs:
        body += [*([""] if body else []), *_section(lg, notices, names, counts)]
    body += ["", "-- "]
    for lg in langs:
        f = _FRAME[lg]
        body += [f["about"], f["change"], f["stop"].format(url=unsubscribe_url(user_id))]
    return subject, "\n".join(body) + "\n"

"""The digest e-mail: what a member has not read yet, once a day or once a week, for the kinds they chose.

Only real content: no mail when nothing is unread, nothing from a feature that is off for this member, nothing about
someone they may no longer see (or muted), and only a neutral line for the private kinds. Things that say the same are
one line with a count, grouped by category, each with the address of the page it is about. It waits for the end of a pause
and of the quiet hours. However much happened, it is one mail of at most MAX_LINES lines."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import release
from agora.core.auth import Principal
from agora.core.ids import utcnow
from agora.core.meetings import web_url
from agora.core.models import User

from . import actors, kinds, mail, notices, sendcheck, suppression
from .hidden import visible_clause
from .models import EmailOutbox, NotificationItem, NotificationPreference
from .pushprivacy import is_private

KIND = "digest"
EVERY = {"daily": timedelta(hours=23), "weekly": timedelta(days=7, hours=-1)}  # the job runs hourly
MAX_LINES = 30
MAX_PER_CATEGORY = 8
MAX_READ = 2000  # items looked at for one digest

_WORDS: dict[str, dict[str, str]] = {
    "en": {"subject": "Your Agora digest: {n} new", "hello": "Hello,",
           "daily": "This is new on Agora since your last digest and still unread:",
           "weekly": "This is new on Agora since your last weekly digest and still unread:",
           "more": "...and {n} more in your notifications.", "open": "Open your notifications: {url}",
           "private": "Something new in a private part of Agora", "plain": "Something new here",
           "requests": "Requests and people", "messages": "Messages", "groups": "Groups", "feed": "Feed",
           "discover": "Discover", "deals": "Deals and work", "tools": "Tools", "ai": "AI agents",
           "recognition": "Recognition", "account": "Your account", "staff": "Staff"},
    "fr": {"subject": "Votre résumé Agora : {n} nouveautés", "hello": "Bonjour,",
           "daily": "Voici ce qui est nouveau sur Agora depuis votre dernier résumé et que vous n’avez pas encore lu :",
           "weekly": "Voici ce qui est nouveau sur Agora depuis votre dernier résumé hebdomadaire et que vous n’avez pas encore lu :",
           "more": "...et {n} de plus dans vos notifications.", "open": "Ouvrir vos notifications : {url}",
           "private": "Du nouveau dans une partie privée d’Agora", "plain": "Du nouveau ici",
           "requests": "Demandes et personnes", "messages": "Messages", "groups": "Groupes", "feed": "Fil",
           "discover": "Découvrir", "deals": "Ententes et travaux", "tools": "Outils", "ai": "Agents IA",
           "recognition": "Reconnaissance", "account": "Votre compte", "staff": "Équipe"},
}


@dataclass
class Line:
    title: str
    category: str
    link: str | None = None
    body: str = ""
    count: int = 1
    links: set[str | None] = field(default_factory=set)


def every(prefs: NotificationPreference) -> str:
    return prefs.digest_every if prefs.digest_every in EVERY else "daily"


def _wanted(prefs: NotificationPreference) -> bool:
    return any(isinstance(f, dict) and f.get("email_digest") for f in (prefs.kinds or {}).values())


def lines_for(db: Session, user_id: str, items: Iterable[NotificationItem], usable: Iterable[str] | None,
              include_body: bool, words: dict[str, str]) -> list[Line]:
    """What the items say, as this member may see it now, oldest first; the same words about the same place once."""
    items = list(items)
    names = actors.names_for(db, user_id, items)
    away: dict[str, bool] = {}
    out: dict[tuple[str, str, str | None], Line] = {}
    for i in items:
        who = sendcheck.subject_id(i.kind, i.data)
        if who and who != user_id:
            if who not in away:
                away[who] = who not in names or sendcheck.kept_away(db, user_id, i.kind, who) is not None
            if away[who]:
                continue
        if is_private(i.kind):
            line = Line(words["private"], "account")
        else:
            view = actors.view(user_id, i.kind, i.title, i.body, i.data, names)
            title = " ".join(str(view["title"]).split())
            body = " ".join(str(view["body"] or "").split())[:200] if include_body else ""
            line = Line(words["plain"] if notices.looks_like_link(title) or not title else title,
                        kinds.category(i.kind), kinds.link(i.kind, view["data"], usable),
                        "" if notices.looks_like_link(body) else body)
        same = out.setdefault((line.category, line.title, line.body), line)
        if same is not line:
            same.count += 1
        same.links.add(line.link)
    for line in out.values():  # one line for several places opens none of them in particular
        line.link = line.link if len(line.links) == 1 else None
    return list(out.values())


def compose(user_id: str, lines: list[Line], total: int, how_often: str, words: dict[str, str]) -> tuple[str, str]:
    """(subject, text)."""
    text = [words["hello"], "", words[how_often], ""]
    room, shown = MAX_LINES, 0
    for cat in kinds.table().categories:
        mine = [x for x in lines if x.category == cat][:min(room, MAX_PER_CATEGORY)]
        if not mine:
            continue
        room -= len(mine)
        text += [words[cat], "-" * len(words[cat])]
        for x in mine:
            shown += x.count
            text.append(f"- {x.title}" + (f" ({x.count})" if x.count > 1 else ""))
            text += [f"  {part}" for part in (x.body, f"{web_url()}{x.link}" if x.link else "") if part]
        text.append("")
    if total > shown:
        text += [words["more"].format(n=total - shown), ""]
    text.append(words["open"].format(url=f"{web_url()}/notifications"))
    lang = "fr" if words is _WORDS["fr"] else "en"
    return words["subject"].format(n=total), "\n".join(text) + "\n" + mail.footer(user_id, lang=lang)


def _due(db: Session, prefs: NotificationPreference, now: datetime) -> User | None:
    from .service import paused_until, quiet_until

    last = mail.aware(prefs.digest_last_sent_at)
    if (last and now - last < EVERY[every(prefs)]) or paused_until(prefs, now) or quiet_until(now, prefs):
        return None
    user = db.get(User, prefs.user_id)
    if user is None or not user.email or user.status != "active" or user.is_agent or not mail.reachable(db, user.id):
        return None
    return user if suppression.may_mail(db, user.email) else None


def send_digests(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Job (hourly): queue each member's digest when it is due."""
    from .service import flags_for

    now = now or utcnow()
    stats = {"queued": 0, "empty": 0, "skipped": 0}
    for prefs in db.scalars(select(NotificationPreference).where(NotificationPreference.email_opt_out.is_(False))).all():
        if not _wanted(prefs):
            continue
        user = _due(db, prefs, now)
        if user is None:
            stats["skipped"] += 1
            continue
        since = mail.aware(prefs.digest_last_sent_at) or now - EVERY[every(prefs)] - timedelta(hours=1)
        usable = set(release.usable_modules(Principal(user.id)))
        items = [i for i in db.scalars(select(NotificationItem).where(
            NotificationItem.user_id == user.id, NotificationItem.read_at.is_(None),
            NotificationItem.created_at > since, visible_clause(NotificationItem.kind, usable))
            .order_by(NotificationItem.created_at.desc()).limit(MAX_READ))
            if not mail.is_security(i.kind) and flags_for(prefs, i.kind)["email_digest"]]
        prefs.digest_last_sent_at = now
        words = _WORDS.get(prefs.language or "en", _WORDS["en"])
        lines = lines_for(db, user.id, reversed(items), usable, bool(prefs.email_include_body), words)
        if not lines:
            stats["empty"] += 1
            continue
        # A digest still waiting (the relay was down) is out of date now: this one says it all.
        for old in db.scalars(select(EmailOutbox).where(EmailOutbox.user_id == user.id, EmailOutbox.kind == KIND,
                                                        EmailOutbox.status == "pending")):
            old.status, old.last_error = "dropped", "newer_digest"
        subject, text = compose(user.id, lines, sum(x.count for x in lines), every(prefs), words)
        mail.queue(db, user.id, KIND, subject, text, now)
        stats["queued"] += 1
    db.flush()
    return stats

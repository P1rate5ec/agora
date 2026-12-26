"""Comparing entries (worker job) and the two-step introduction.

Rules that hold everywhere in this file:
- Both sides consent before either learns anything about the other: first pen names, then, separately, real names.
- What one side sees never tells what the other side answered, blocked, changed or deleted: a match that cannot go on
  looks the same as one still waiting for an answer, until it runs out for both.
- Every step checks again that the two may be introduced (`independent`, `_may_reach`), not only the first."""
from __future__ import annotations

import logging
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from agora.core import embeddings, events
from agora.core.db import cosine
from agora.core.groups import groups_of, is_member
from agora.core.ids import utcnow
from agora.core.models import User
from agora.core.notify import notify

from . import compare
from . import signature as sg
from .models import AnomalyEntry, AnomalyMatch
from .service import aware, match_after, signature_of

log = logging.getLogger("agora.anomaly")

COOLDOWN_DAYS = 7  # after a match, neither person gets another one for this long
ACCOUNT_DAYS = 14  # accounts younger than this are not matched
OPEN_WINDOW_DAYS = 90
MAX_NOT_YES = 3  # matches in that window a person has not said yes to; more pause new ones
MATCH_TTL_DAYS = 60
VOID = ("void_a", "void_b", "void_ab")  # who left before the introduction
MESSAGE = "Someone else has logged a similar anomaly."
NOTE = "We both logged a similar unexplained result in the Anomaly Drawer."


# ---- may these two be introduced? ---------------------------------------------------------------------------------

def _may_reach(db: Session, a: str, b: str) -> bool:
    from agora.modules.moderation import api as moderation

    return moderation.may_reach(db, a, b)


def independent(db: Session, a: AnomalyEntry, b: AnomalyEntry) -> bool:
    """Different people who may contact each other, share no group, are not (nearly) connected and never published
    together. A check that cannot run raises: nobody is introduced on a guess."""
    from agora.modules.integrations import api as integrations
    from agora.modules.requests import api as requests

    ua, ub = a.creator_id, b.creator_id
    if ua == ub or not _may_reach(db, ua, ub):
        return False
    if {g.id for g in groups_of(db, ua)} & {g.id for g in groups_of(db, ub)}:
        return False
    if (a.group_id and is_member(db, a.group_id, ub)) or (b.group_id and is_member(db, b.group_id, ua)):
        return False
    if requests.are_connected(db, ua, ub) or requests.has_pending(db, ua, ub):
        return False
    return not integrations.coauthor_keys(db, ua) & integrations.coauthor_keys(db, ub)


def _of_user(user_id: str) -> Any:
    return or_(AnomalyMatch.user_a == user_id, AnomalyMatch.user_b == user_id)


def _ready(db: Session, user_id: str, now: datetime) -> bool:
    """Established account, not matched in the last days, not collecting matches without ever saying yes."""
    u = db.get(User, user_id)
    if u is None or u.is_agent or aware(u.created_at) > now - timedelta(days=ACCOUNT_DAYS):
        return False
    rows = db.execute(select(AnomalyMatch).where(_of_user(user_id))).scalars().all()
    if any(aware(m.created_at) > now - timedelta(days=COOLDOWN_DAYS) for m in rows):
        return False
    recent = [m for m in rows if aware(m.created_at) > now - timedelta(days=OPEN_WINDOW_DAYS)]
    return sum(1 for m in recent if not (m.consent_a if m.user_a == user_id else m.consent_b)) < MAX_NOT_YES


def _met_before(db: Session, a: str, b: str) -> bool:
    """Two people are proposed to each other once, whatever came of it."""
    return db.execute(select(AnomalyMatch.id).where(or_(
        (AnomalyMatch.user_a == a) & (AnomalyMatch.user_b == b),
        (AnomalyMatch.user_a == b) & (AnomalyMatch.user_b == a)))).first() is not None


# ---- the job ------------------------------------------------------------------------------------------------------

def _embed(entries: list[AnomalyEntry], mid: str) -> None:
    """Vectors for the entries whose owners asked for it, made by the model in use now."""
    todo = [e for e in entries if e.mode == "server" and e.compare_meaning and e.embedder != mid]
    for i in range(0, len(todo), 32):
        part = todo[i:i + 32]
        texts = [sg.story_text({k: getattr(e, k) for k in ("observed", "quantity", "expected", "conditions")}) for e in part]
        for e, vec in zip(part, embeddings.get_embedder().embed(texts), strict=True):
            e.vector, e.embedder = vec, mid


def _candidates(entries: list[AnomalyEntry]) -> list[tuple[float, AnomalyEntry, AnomalyEntry, list[str]]]:
    """Every pair that passes both gates, best first. Only pairs that share a word for what was studied are compared."""
    mid = compare.model_id(embeddings.get_embedder())
    least = compare.meaning_min(mid)
    if least is not None:
        _embed(entries, mid)
    signed = [(e, s) for e in entries if (s := signature_of(e)) is not None]
    by_word: dict[str, list[int]] = defaultdict(list)
    out = []
    for i, (e, s) in enumerate(signed):
        keys = s.words["system"] if s.scrambled else frozenset(map(sg.scramble, s.words["system"]))
        for j in sorted({j for k in keys for j in by_word[k]}):
            o, t = signed[j]
            if o.creator_id == e.creator_id:
                continue
            both = least is not None and e.compare_meaning and o.compare_meaning and e.embedder == o.embedder == mid
            r = compare.compare(s, t, cosine(e.vector, o.vector) if both else None, least)
            if r.match:
                out.append((r.total, *sorted((e, o), key=lambda x: x.id), r.same()))
        for k in keys:
            by_word[k].append(i)
    return sorted(out, key=lambda c: (-c[0], c[1].id, c[2].id))


def find_matches(db: Session, now: datetime | None = None) -> int:
    """Daily job: close what has run out, then propose the best new pairs. Returns the number of new matches."""
    from agora.jobs import commit_point, each_item

    now = now or utcnow()
    for m in db.execute(select(AnomalyMatch).where(AnomalyMatch.status.in_(("pending", "introduced", *VOID)))).scalars().all():
        with each_item(db, "anomaly match"):
            if _expires(m) <= now:
                m.status, m.closed_at = "closed", now
            else:
                settle(db, m, now)
    rows = db.execute(select(AnomalyEntry).where(AnomalyEntry.status == "active", AnomalyEntry.seek_match.is_(True))).scalars().all()
    candidates = _candidates([e for e in rows if match_after(e) <= now])
    commit_point(db)
    made = 0
    for _score, a, b, same in candidates:
        with each_item(db, "anomaly pair"):
            if _propose(db, a, b, same, now):
                made += 1
    return made


def _propose(db: Session, a: AnomalyEntry, b: AnomalyEntry, same: list[str], now: datetime) -> bool:
    db.refresh(a)
    db.refresh(b)
    if any(e.status != "active" or not e.seek_match or match_after(e) > now for e in (a, b)):
        return False  # changed while the job was running
    if (_met_before(db, a.creator_id, b.creator_id) or not _ready(db, a.creator_id, now) or not _ready(db, b.creator_id, now)
            or not independent(db, a, b)):
        return False
    m = AnomalyMatch(entry_a=a.id, entry_b=b.id, user_a=a.creator_id, user_b=b.creator_id, same=same, created_at=now,
                     expires_at=now + timedelta(days=MATCH_TTL_DAYS))
    db.add(m)
    db.flush()
    for uid, eid in ((m.user_a, m.entry_a), (m.user_b, m.entry_b)):
        notify(db, uid, "anomaly.match", "Someone else has logged a similar anomaly",
               "No details or identity are shared. You can choose whether to be introduced.", {"match_id": m.id, "entry_id": eid})
    events.publish(db, "anomaly.matched", {"match_id": m.id})  # no entry content, no user ids
    return True


# ---- the two steps ------------------------------------------------------------------------------------------------

def _expires(m: AnomalyMatch) -> datetime:
    return aware(m.expires_at) if m.expires_at else aware(m.created_at) + timedelta(days=MATCH_TTL_DAYS)


def _other(m: AnomalyMatch, viewer: str) -> str:
    return m.user_b if m.user_a == viewer else m.user_a


def _tell(db: Session, m: AnomalyMatch, kind: str, title: str, body: str, skip: str | None) -> None:
    for uid in (m.user_a, m.user_b):
        if uid != skip:
            notify(db, uid, kind, title, body, {"match_id": m.id})


def settle(db: Session, m: AnomalyMatch, now: datetime | None = None, actor: str | None = None) -> None:
    """Moves on when both agreed and they may (still) be introduced; otherwise nothing changes and nobody is told."""
    now = now or utcnow()
    if m.status == "pending" and m.consent_a and m.consent_b:
        a, b = db.get(AnomalyEntry, m.entry_a), db.get(AnomalyEntry, m.entry_b)
        if a is None or b is None or not independent(db, a, b):
            return
        m.status, m.expires_at = "introduced", now + timedelta(days=MATCH_TTL_DAYS)
        events.publish(db, "anomaly.introduced", {"match_id": m.id})
        _tell(db, m, "anomaly.introduced", "You both said yes", "You can now see each other's pen name in the Anomaly Drawer.", actor)
    elif m.status == "introduced" and m.names_a and m.names_b and _may_reach(db, m.user_a, m.user_b):
        m.status, m.expires_at = "connected", None
        second = actor or m.user_b
        _request(db, second, _other(m, second))
        _tell(db, m, "anomaly.connected", "You can now see each other's name", "You both chose to share your name.", actor)
    db.flush()


def _request(db: Session, sender: str, target: str) -> None:
    """Both asked for this, so the connect request is sent for them. If it cannot be, the profile link remains."""
    from agora.modules.requests import api as requests

    if requests.are_connected(db, sender, target) or requests.has_pending(db, sender, target):
        return
    try:
        with db.begin_nested():
            requests.create_request(db, sender, target, NOTE)
    except Exception as exc:  # noqa: BLE001 - daily limit, contact settings
        log.info("anomaly connect request not sent: %s", type(exc).__name__)


def _open(m: AnomalyMatch, *statuses: str) -> None:
    if m.status not in statuses or (m.status != "connected" and _expires(m) <= utcnow()):
        raise LookupError("This match has ended.")


def consent(db: Session, m: AnomalyMatch, user_id: str, agree: bool) -> None:
    """Step 1. A no can become a yes while the match is open; after the introduction use `end`."""
    first = m.user_a == user_id
    _open(m, "pending", *VOID)
    if _left(m, user_id):
        raise LookupError("This match has ended.")  # their own entry changed or is gone; the other side's never shows
    if first:
        m.consent_a = agree
    else:
        m.consent_b = agree
    settle(db, m, actor=user_id)
    db.flush()


def share_name(db: Session, m: AnomalyMatch, user_id: str, agree: bool) -> None:
    """Step 2, after the introduction. Can be taken back until the other side agreed too."""
    _open(m, "introduced")
    if m.user_a == user_id:
        m.names_a = agree
    else:
        m.names_b = agree
    settle(db, m, actor=user_id)
    db.flush()


def _left(m: AnomalyMatch, user_id: str) -> bool:
    return m.status in VOID and ("a" if m.user_a == user_id else "b") in m.status.removeprefix("void_")


def _leave(m: AnomalyMatch, user_id: str) -> None:
    """One side is out. Before the introduction the other side is not told (`VOID`); after it, the match ends."""
    if m.status == "pending" or m.status in VOID:
        sides = {"a" if m.user_a == user_id else "b", *(m.status.removeprefix("void_") if m.status in VOID else "")}
        m.status = "void_" + "".join(sorted(sides))
        if m.user_a == user_id:
            m.consent_a = False
        else:
            m.consent_b = False
    elif m.status in ("introduced", "connected"):
        m.status, m.closed_at = "closed", utcnow()


def end(db: Session, m: AnomalyMatch, user_id: str) -> None:
    _open(m, "introduced", "connected")
    _leave(m, user_id)
    db.flush()


def leave_all(db: Session, e: AnomalyEntry) -> None:
    """The entry changed, stopped looking for matches or is gone: its matches do not rest on it any more. Two people
    who already shared their names keep that."""
    db.flush()
    for m in db.execute(select(AnomalyMatch).where(or_(AnomalyMatch.entry_a == e.id, AnomalyMatch.entry_b == e.id),
                                                   AnomalyMatch.status.in_(("pending", "introduced", *VOID)))
                        .with_for_update().execution_options(populate_existing=True)).scalars().all():
        _leave(m, e.creator_id)
    db.flush()


def report(db: Session, m: AnomalyMatch, user_id: str, reason: str, details: str) -> None:
    """About the person behind the pen name. Filed without showing the reporter whom it is about; staff see it."""
    from agora.modules.moderation import api as moderation

    _open(m, "introduced", "connected")
    if not moderation.allow_action(db, user_id, "anomaly.report", 3, 86400):
        raise LookupError("You have sent several reports today. Please try again tomorrow.")
    other = _other(m, user_id)
    moderation.system_report(db, "user", other, reason, f"Anomaly Drawer introduction {m.id}, reported by the other side: {details}",
                             target_user_id=other)


# ---- what each side sees ------------------------------------------------------------------------------------------

def _day(dt: datetime) -> str:
    return date(dt.year, dt.month, dt.day).isoformat()


def view(db: Session, m: AnomalyMatch, viewer: str) -> dict[str, Any]:
    from agora.modules.profile import api as profile

    first = m.user_a == viewer
    mine, theirs = (m.entry_a, m.entry_b) if first else (m.entry_b, m.entry_a)
    my_consent = m.consent_a if first else m.consent_b
    my_entry, other = db.get(AnomalyEntry, mine), _other(m, viewer)
    status = "closed" if _left(m, viewer) else "pending" if m.status in VOID else m.status
    if status in ("pending", "introduced") and _expires(m) <= utcnow():
        status = "closed"
    if status == "pending" and my_consent is False:
        status = "declined"
    if status == "connected" and not _may_reach(db, viewer, other):
        status = "closed"
    d: dict[str, Any] = {
        "match_id": m.id, "my_entry_id": mine, "my_entry_label": (my_entry.label or my_entry.system) if my_entry else None,
        "my_consent": my_consent, "my_name_shared": m.names_a if first else m.names_b, "status": status,
        "same": list(m.same or []), "message": MESSAGE, "created_on": _day(aware(m.created_at)),
        "ends_on": _day(_expires(m)) if status in ("pending", "declined", "introduced") else None}
    if status in ("introduced", "connected"):
        their_entry = db.get(AnomalyEntry, theirs)
        d["introduction"] = {"handle": m.handle, "persona": profile.persona_for(db, other),
                             "their_logged_on": _day(aware(their_entry.created_at)) if their_entry else None}
    if status == "connected":
        from agora.modules.requests import api as requests

        u = db.get(User, other)
        d["person"] = {"user_id": other, "display_name": u.display_name if u else "",
                       "request": "connected" if requests.are_connected(db, viewer, other)
                       else "pending" if requests.has_pending(db, viewer, other) else "none"}
    return d


def mine(db: Session, user_id: str) -> list[dict[str, Any]]:
    """Newest first. A match whose own entry was deleted is gone for the person who deleted it."""
    rows = db.execute(select(AnomalyMatch).where(_of_user(user_id)).order_by(AnomalyMatch.created_at.desc())).scalars().all()
    ids = {m.entry_a if m.user_a == user_id else m.entry_b for m in rows}
    alive = set(db.execute(select(AnomalyEntry.id).where(AnomalyEntry.id.in_(ids), AnomalyEntry.status == "active")).scalars()) if ids else set()
    return [view(db, m, user_id) for m in rows
            if (m.entry_a if m.user_a == user_id else m.entry_b) in alive or m.status == "connected"]


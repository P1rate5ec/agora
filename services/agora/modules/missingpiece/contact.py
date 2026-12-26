"""Who may be asked, and how often. Every notice Missing Piece sends to someone other than its author goes through here.

A person is asked on behalf of `sender` only when a connect request from `sender` would land in their normal inbox
(moderation: reachable accounts, no block, the rule for younger members, contact preferences, not restricted), they
have not muted `sender` or a word in the text, "ask me" is on in their Missing Piece settings, and they can open
Missing Piece themselves (in a labs/alpha/beta release nobody outside the cohort is contacted).
All of it is read at the moment of contact, never remembered from an earlier wave."""
from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import datetime, timedelta
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core import release
from agora.core.auth import Principal
from agora.core.errors import BadRequest
from agora.core.ids import utcnow
from agora.core.models import User

from .models import MPPing, MPRequest, MPSettings, OpportunityAsk, TeamInvite

WEEKLY_PING_CAP = 3  # asks per person per rolling 7 days: Missing Piece requests and "join a team?" together
WEEKLY_TEAM_INVITE_CAP = 3
DAY = 86_400
WITHHELD = "withheld"  # an ask that was counted for its sender and never delivered (see `verdict`)


def mod():
    from agora.modules.moderation import api  # core module: an import error is an error, never "allowed"

    return api


def check_text(*texts: str) -> None:
    for t in texts:
        if t:
            allowed, reasons = mod().check_text(t)
            if not allowed:
                from agora.modules.moderation.api import plain_reasons

                raise BadRequest("text not allowed: " + plain_reasons(reasons))


def limit(db: Session, user_id: str, action: str, times: int, what: str, per_seconds: int = DAY) -> None:
    if not mod().allow_action(db, user_id, f"missingpiece.{action}", times, per_seconds):
        raise HTTPException(status_code=429, detail=f"you have reached today's limit for {what}")


def spend(db: Session, user_id: str, action: str, times: int, what: str) -> None:
    """Count one try and keep the count even when the request is refused afterwards (a refusal rolls back everything
    not yet committed). For a route's first step only: an answer about other people must not be free to repeat."""
    limit(db, user_id, action, times, what)
    db.commit()


def visible_page(fetch: Callable[[int, int], list[Any]], show: Callable[[list[Any]], list[dict]], limit: int, offset: int) -> list[dict]:
    """`limit` rows the reader may see, after `offset` such rows. `fetch(offset, n)` reads rows in order, `show` leaves
    out the hidden ones. Hidden rows are read past, so a short page always means the end of the list."""
    out: list[dict] = []
    skip, at, step = offset, 0, max(50, limit)
    while len(out) < limit:
        rows = fetch(at, step)
        seen = show(rows)
        out += seen[skip:]
        skip = max(0, skip - len(seen))
        at += len(rows)
        if len(rows) < step:
            break
    return out[:limit]


def lock_budgets(db: Session) -> None:
    """Serialize "count this week's asks, then ask" until the transaction ends, so two requests posted at the same
    moment cannot both use a person's last free slot. SQLite serializes writers by itself."""
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext('missingpiece.budget'))"))


def pings_enabled(db: Session, user_id: str) -> bool:
    row = db.execute(select(MPSettings).where(MPSettings.user_id == user_id)).scalar_one_or_none()
    return True if row is None else row.pings_enabled


def set_pings_enabled(db: Session, user_id: str, enabled: bool) -> None:
    q = select(MPSettings).where(MPSettings.user_id == user_id)
    row = db.execute(q).scalar_one_or_none()
    if row is None:
        try:
            with db.begin_nested():
                db.add(MPSettings(user_id=user_id, pings_enabled=enabled))
                db.flush()
            return
        except IntegrityError:  # saved by a parallel request
            row = db.execute(q).scalar_one()
    row.pings_enabled = enabled
    db.flush()


def pings_this_week(db: Session, user_id: str, now: datetime | None = None, sender: str | None = None) -> int:
    """Asks received; offers the person made themselves from the board do not count. For `sender`, their own withheld
    asks use up a place as delivered ones do: the budget must not give away that they were withheld."""
    since = (now or utcnow()) - timedelta(days=7)
    pings = db.execute(select(func.count()).select_from(MPPing).where(
        MPPing.user_id == user_id, MPPing.created_at >= since, MPPing.source != "board",
        (MPPing.status != WITHHELD) | MPPing.request_id.in_(select(MPRequest.id).where(MPRequest.author_id == sender)))).scalar_one()
    return pings + db.execute(select(func.count()).select_from(OpportunityAsk).where(
        OpportunityAsk.user_id == user_id, OpportunityAsk.created_at >= since,
        (OpportunityAsk.status != WITHHELD) | (OpportunityAsk.asker_id == sender))).scalar_one()


def team_invites_this_week(db: Session, user_id: str) -> int:
    return db.execute(select(func.count()).select_from(TeamInvite).where(
        TeamInvite.user_id == user_id, TeamInvite.created_at >= utcnow() - timedelta(days=7))).scalar_one()


def verdict(db: Session, sender: str, target: str, about: str) -> str:
    """"ask", "no", or "withhold": they would be asked, but `sender` blocked or muted them. The sender is told how many
    people were asked, never who, so their own block must not change that number: such an ask is recorded and counted
    like any other, and never delivered."""
    m = mod()
    user = db.get(User, target)
    if user is None or user.is_agent or not release.may_use("missingpiece", Principal(target)):
        return "no"
    if m.can_request(db, sender, target, own_block=False) != (True, "ok"):  # refused, or would go quietly to the filtered folder
        return "no"
    if not pings_enabled(db, target) or sender in m.muted_ids(db, target) or m.text_is_muted(m.muted_words(db, target), about):
        return "no"
    return "withhold" if sender in m.blocked_by(db, target) or target in m.muted_ids(db, sender) else "ask"


def may_ask(db: Session, sender: str, target: str, about: str) -> bool:
    return verdict(db, sender, target, about) == "ask"


def shown_to(db: Session, viewer_id: str, user_ids: Iterable[str]) -> dict[str, str]:
    """{user id: name} for the people `viewer_id` may see now: reachable, no block either way, and the rule for
    younger members. Everyone else is left out, for whatever reason."""
    ids = {u for u in user_ids if u}
    if not ids:
        return {}
    from agora.modules.profile.api import visible_names

    m = mod()
    minors = m.minor_ids(db, ids | {viewer_id})
    viewer_minor = viewer_id in minors
    ids = {u for u in ids if u == viewer_id or (u in minors) == viewer_minor or m.teen_pair_allowed(db, viewer_id, u)}
    names = dict(visible_names(db, ids, viewer_id))
    if viewer_id in ids and (me := db.get(User, viewer_id)) is not None:
        names[viewer_id] = me.display_name
    return names


def one_shown(db: Session, viewer_id: str, user_id: str) -> str | None:
    return shown_to(db, viewer_id, [user_id]).get(user_id)

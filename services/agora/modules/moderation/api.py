"""What other modules may call. Import lazily and degrade gracefully if this module is missing."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from . import names, newcomers, service
from . import safety as _safety
from .content import Surface  # noqa: F401 - what a module's reportable.py is made of
from .desk import Waiting  # noqa: F401 - staff work of a feature, also in reportable.py
from .filter import check_text as _check_text
from .filter import plain_reasons as _plain_reasons


def is_blocked(db: Session, a: str, b: str) -> bool:
    """True if either user blocked the other."""
    return service.is_blocked(db, a, b)


def blocked_by(db: Session, user_id: str) -> set[str]:
    """Ids of users who blocked `user_id` (one direction only)."""
    return service.blocked_by(db, user_id)


def may_reach(db: Session, a: str, b: str) -> bool:
    """THE contact rule: both accounts may be reached at all (`is_reachable`), no block either way and the rule for
    younger members holds (audit N2). Use on every path that creates contact or a shared space or shows one member
    to another: requests, invites, follows, replies, mentions, answers, awards, interviews, DMs, suggestions."""
    return _safety.may_reach(db, a, b)


def may_deliver(db: Session, actor: str, other: str) -> bool:
    """`may_reach` without `actor`'s own block, for features where `other` is still unnamed to `actor`: an answer that
    changes when you block someone tells you that it is them. `other`'s block counts."""
    return _safety.may_deliver(db, actor, other)


def is_reachable(db: Session, user_id: str) -> bool:
    """May this account be reached or shown to others at all? Active and past the sign-up age check (an owned agent:
    while its owner is). False for banned, deactivated, deleted, age-held, new or never-checked accounts."""
    from . import reach

    return reach.is_reachable(db, user_id)


def reachable_ids(db: Session, user_ids: Any) -> set[str]:
    """The subset of `user_ids` that `is_reachable` (batch, for lists and search results)."""
    from . import reach

    return reach.reachable_ids(db, user_ids)


def requestable_ids(db: Session, sender: str, targets: Any) -> set[str]:
    """Batch `can_request(...)[0]`: the targets `sender` may send a connect request to (filtered or not), in a fixed
    number of queries (people search, suggestions)."""
    from . import batch

    return batch.requestable_ids(db, sender, targets)


def minor_ids(db: Session, user_ids: Any) -> set[str]:
    """Batch `is_minor`: the younger members among `user_ids`."""
    from . import batch

    return batch.minor_ids(db, user_ids)


def blocked_ids(db: Session, user_id: str) -> set[str]:
    """Ids of users blocked by, or blocking, `user_id`."""
    return service.blocked_ids(db, user_id)


def check_text(text: str) -> tuple[bool, list[str]]:
    """(allowed, reasons). Conservative filter; see filter.py."""
    return _check_text(text)


def plain_reasons(reasons: list[str]) -> str:
    """The reasons of `check_text` as words for the author ("it has too many links, or the same link twice")."""
    return _plain_reasons(reasons)


def check_name(name: str) -> str:
    """A name somebody chose for themselves, a group, a community or an agent, without invisible characters; 400 when it
    looks like it comes from Agora or its staff (names.py)."""
    return names.check_name(name)


def allow_action(db: Session, user_id: str, action: str, limit: int, per_seconds: int) -> bool:
    """DB-backed sliding-window rate limit. Records the attempt when allowed."""
    return service.allow_action(db, user_id, action, limit, per_seconds)


def new_account_cap(db: Session, user_id: str, action: str) -> int | None:
    """How many of `action` a day while this account is new (newcomers.py); None: no extra limit. For a module that
    counts its own rows; `allow_action` applies it by itself."""
    return newcomers.daily_cap(db, user_id, action)


def report(db: Session, reporter_id: str, kind: str, target_id: str, reason: str, details: str = "") -> str:
    """File a report into the moderation queue. Returns the report id. kind: user|chat_message|feed_status|profile|group|agent|question|question_post|content|other;
    for `content` the target id is "<module>:<key>:<row id>" (content.py)."""
    return service.create_report(db, reporter_id, kind, target_id, reason, details).id


def system_report(db: Session, kind: str, target_id: str, reason: str, details: str = "",
                  target_user_id: str | None = None) -> str:
    """File a report on behalf of Agora itself (no member is the reporter: it never shows in anyone's "my reports" or
    export). `target_user_id` is bound by the calling module on the server. `reason` must be one of service.REASONS."""
    return service.create_report(db, None, kind, target_id, reason, details, target_user_id=target_user_id,
                                 source="system").id


def open_work(db: Session, since: Any, now: Any, overdue_hours: int = 48) -> dict[str, int]:
    """Counts only, for the staff alert: open reports and appeals, how many are newer than `since`, how many reports
    have waited longer than `overdue_hours`. Urgent reports (service.URGENT_REASONS) are counted apart from the others."""
    return service.open_work(db, since, now, overdue_hours)


def waiting(db: Session) -> dict[str, dict[str, Any]]:
    """{"reports" | "appeals": {"count", "oldest_at"}} of what waits on staff. Counts and times only."""
    return service.waiting(db)


def second_person(db: Session, viewer_id: str) -> list[dict[str, Any]]:
    """Decisions that wait for a second staff member (desk.py). For staff screens."""
    from . import desk

    return desk.second_person(db, viewer_id)


def feature_work(db: Session, admin: bool) -> list[dict[str, Any]]:
    """What each running feature leaves for staff: counts and ages (desk.py)."""
    from . import desk

    return desk.feature_work(db, admin)


def safeguards(db: Session) -> dict[str, bool]:
    """Staff tools that the operator switches on by a setting: {freeze, evidence, pictures}."""
    from . import settings

    return {"freeze": settings.freeze().who != "off", "evidence": settings.evidence_on(), "pictures": settings.image_scan() != "off"}


def upheld_report_count(db: Session, target_kind: str, target_ids: Any) -> int:
    """How many reports against these targets were resolved against them (any resolution but "dismiss"). Used by the
    agent passport's track record, so a passport never has to read this module's tables itself."""
    from sqlalchemy import select

    from .models import Report

    ids = [str(t) for t in target_ids if t]
    if not ids:
        return 0
    rows = db.execute(select(Report.resolution).where(Report.target_kind == target_kind, Report.target_id.in_(ids),
                                                      Report.status == "resolved")).scalars()
    return sum(1 for res in rows if res not in (None, "dismiss"))


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    """This module's data about the user (GDPR export)."""
    return service.export_user_data(db, user_id)


# ---- personal safety controls (see safety.py). None of these remove anyone's speech.
def muted_ids(db: Session, user_id: str) -> set[str]:
    """Ids the member muted: hide their posts and messages from this member only."""
    return _safety.muted_ids(db, user_id)


def restricted_ids(db: Session, user_id: str) -> set[str]:
    """Ids the member restricted: their connect requests go silently to the filtered folder."""
    return _safety.restricted_ids(db, user_id)


def muted_words(db: Session, user_id: str) -> list[str]:
    """The member's active muted words/phrases (lower-cased; expired ones left out)."""
    return _safety.muted_words(db, user_id)


def text_is_muted(words: list[str], text: str) -> bool:
    """True if `text` contains one of `words` as a whole word or phrase (case-insensitive)."""
    return _safety.text_is_muted(words, text)


def contact_prefs(db: Session, user_id: str) -> dict[str, Any]:
    """{allow: everyone|fields|groups|nobody, outside: filter|refuse, limited: bool}."""
    return _safety.contact_prefs(db, user_id)


def can_request(db: Session, sender: str, target: str, own_block: bool = True) -> tuple[bool, str]:
    """(False, blocked|teen_protection|not_accepting) refuse; (True, filtered) silent filtered folder; (True, ok).
    `own_block=False`: as if `sender` had not blocked `target` (see `may_deliver`)."""
    if own_block:
        return _safety.can_request(db, sender, target)
    return _safety.can_request(db, sender, target, own_block=False)


TEEN_MESSAGE = _safety.TEEN_MESSAGE


def is_minor(db: Session, user_id: str) -> bool:
    """Passed the age check as 13-17, whatever the current minimum (account.api.is_younger_member: not adult-confirmed,
    and checked or age-held). The one place this rule lives."""
    return _safety.is_minor(db, user_id)


def share_group(db: Session, a: str, b: str) -> bool:
    """Both are members of a group that is not self-join (discuss groups do not count)."""
    return _safety.share_group(db, a, b)


def teen_pair_allowed(db: Session, a: str, b: str) -> bool:
    """False when exactly one is a younger member and they are neither connected nor in a group the younger member
    chose (see moderation/teen.py)."""
    return _safety.teen_pair_allowed(db, a, b)


def reconcile_engine_blocks(db: Session) -> dict[str, int]:
    """Nightly reconciliation (reconcile module): queue engine fixes where chat/feed disagree with Agora's blocks."""
    return service.reconcile_engine_blocks(db)


def staff_action(db: Session, actor_id: str, actor_is_admin: bool, user_id: str, action: str,
                 reason: str = "") -> dict[str, Any]:
    """Two-person direct ban / suspend / unban (staff_actions.py). The first staff call proposes, a different staff
    member's call applies. Returns {"state": "proposed" | "applied", "report_id"}. Raises Forbidden/NotFound/Conflict."""
    from . import staff_actions

    return staff_actions.act(db, actor_id, actor_is_admin, user_id, action, reason)


# ---- before an upload or a deletion
def check_image(user_id: str, data: bytes, surface: str) -> None:
    """Known-image check (imagescan.py; off unless the operator turns it on). Call it on every path that takes a picture,
    with the bytes as uploaded, before storing them or sending them on. Returns None when the picture may be used; raises
    400 (refused) or 503 (cannot be checked now). `surface`: "feed", "avatar", "figure", ... Blocking and without the
    caller's session: in an async route use `await run_in_threadpool(check_image, ...)`."""
    from . import imagescan

    imagescan.check_image(user_id, data, surface)


def before_delete(db: Session, kind: str, target_id: str, trigger: str = "member_deleted",
                  item: dict[str, Any] | None = None) -> int:
    """Call before a member's own content is deleted for good (kinds as in `report`): keeps a copy when a serious report
    about it is open (evidence.py; off unless the operator turns it on), else does nothing. Never refuses the deletion.
    `trigger`: "auto_hidden" when Agora itself hides it. `item`: {"text", "written_at", "sender"} if already at hand."""
    from . import evidence

    return evidence.before_delete(db, kind, target_id, trigger, item)


def evidence_held_back(db: Session, user_id: str) -> set[str]:
    """Ids of kept copies about this member that their own access list must not show yet (staffaudit)."""
    from . import evidence

    return evidence.held_back(db, user_id)


def expire_freezes(db: Session, now: Any = None) -> dict[str, int]:
    """Job: end the emergency freezes whose time is up (freeze.py)."""
    from . import freeze

    return freeze.expire_due(db, now=now)


def purge_evidence(db: Session, now: Any = None) -> dict[str, int]:
    """Job: delete the evidence whose time is up (evidence.py)."""
    from . import evidence

    return evidence.purge(db, now=now)


def purge_removed(db: Session, now: Any = None) -> dict[str, int]:
    """Job: delete the copies of removed text that nobody can appeal for any more (content.py)."""
    from . import content

    return content.purge(db, now=now)


PERIODIC_JOBS = [("moderation.expire_freezes", expire_freezes, 300), ("moderation.purge_evidence", purge_evidence, 3600),
                 ("moderation.purge_removed", purge_removed, 3600)]


# Report kinds that belong to one module, for the staff figures of a newly switched-on feature.
_KINDS_OF = {"chat": ("chat_message",), "feed": ("feed_status",), "groups": ("group",), "profile": ("profile", "user"),
             "agents": ("agent",)}


def reports_about(db: Session, module: str, since: datetime, until: datetime) -> int:
    """How many reports members filed about this module's things in the period. A number only."""
    from sqlalchemy import func, or_, select

    from .models import Report

    mine = or_(Report.target_kind.in_(_KINDS_OF.get(module, ())), Report.target_id.startswith(f"{module}:", autoescape=True))
    return int(db.scalar(select(func.count()).select_from(Report).where(
        Report.source == "user", Report.created_at >= since, Report.created_at < until, mine)) or 0)

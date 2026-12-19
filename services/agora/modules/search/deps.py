"""Lazy access to other modules (parallel build: any of them may be missing or older) and shared lookups."""
from __future__ import annotations

import importlib
import logging
from types import ModuleType
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups as core_groups
from agora.core.config import get_settings
from agora.core.models import User

log = logging.getLogger("agora.search")


def lazy(path: str) -> ModuleType | None:
    """Import `agora.modules.<path>` or return None when that module is not there (yet)."""
    try:
        return importlib.import_module(f"agora.modules.{path}")
    except Exception:  # noqa: BLE001 - a missing or broken module just switches that source off
        return None


class Unavailable(Exception):
    """This source cannot be searched here; the message is shown to the member."""


NOT_NOW = "Search is not available right now. Try again later."


def safety(path: str) -> ModuleType | None:
    """`lazy` for a module a safety rule depends on (blocks, age rules, privacy settings). Every such module ships
    with Agora, so in production a module that does not import makes the source unavailable (fail closed) instead of
    switching the rule off; None is only possible in a development stack without that module."""
    mod = lazy(path)
    if mod is None and get_settings().is_production:
        log.error("safety_check_failed check=search_import module=%s", path)
        raise Unavailable(NOT_NOW)
    return mod


def blocked(db: Session, user_id: str, strict: bool = False) -> set[str]:
    """Users blocked by, or blocking, `user_id` (both directions). When blocks cannot be read the source is reported
    unavailable instead of showing results that may include blocked people (fail closed). `strict` also refuses a
    stack without the moderation module; people search passes False only so a development stack without that module
    still works (production never does: `safety`)."""
    mod = safety("moderation.api")
    if mod is None:
        if strict:
            raise Unavailable(NOT_NOW)
        return set()
    try:
        return set(mod.blocked_ids(db, user_id))
    except Exception as exc:
        log.warning("safety_check_failed check=search_blocked_ids")
        raise Unavailable(NOT_NOW) from exc


def hidden_from_search(db: Session, user_ids: set[str]) -> set[str]:
    """Members who turned "appear in search" off (account.api.hidden_from_search_ids). Fails closed: when the setting
    cannot be read, people search is unavailable rather than showing someone who opted out."""
    acct = safety("account.api")
    fn = getattr(acct, "hidden_from_search_ids", None) if acct else None
    if fn is None:
        if acct is not None:  # the module is there but too old to know the setting: never guess "shown"
            raise Unavailable(NOT_NOW)
        return set()
    try:
        return set(fn(db, user_ids))
    except Exception as exc:
        log.warning("safety_check_failed check=search_opt_out")
        raise Unavailable(NOT_NOW) from exc


def teen_hidden(db: Session, viewer_id: str, author_ids: set[str]) -> set[str]:
    """Authors who are 13 to 17 and whom the viewer may not reach under the teen rule (moderation.teen_pair_allowed).
    Fails closed: without the moderation module every younger author is hidden; on error the source is unavailable."""
    mod = lazy("moderation.api")
    out: set[str] = set()
    try:
        for uid in author_ids:
            if uid == viewer_id:
                continue
            if mod is None:
                acct = lazy("account.api")
                if acct is not None and _flag(acct, "is_younger_member", db, uid):
                    out.add(uid)
                continue
            if mod.is_minor(db, uid) and not mod.teen_pair_allowed(db, viewer_id, uid):
                out.add(uid)
    except Exception as exc:
        log.warning("search: teen check failed")
        raise Unavailable("Search is not available right now. Try again later.") from exc
    return out


def users_by(db: Session, column: Any, values: set[str]) -> dict[str, User]:
    """{value of `column`: User} for the given values (one query)."""
    vals = [v for v in values if v]
    if not vals:
        return {}
    rows = db.execute(select(User).where(column.in_(vals))).scalars().all()
    return {str(getattr(u, column.key)): u for u in rows}


def _flag(mod: ModuleType | None, name: str, db: Session, user_id: str) -> bool:
    fn = getattr(mod, name, None) if mod else None
    try:
        return bool(fn(db, user_id)) if fn else False
    except Exception:  # noqa: BLE001
        return False


def shares_group(db: Session, a: str, b: str) -> bool:
    mine = {g.id for g in core_groups.groups_of(db, a)}
    return bool(mine) and any(g.id in mine for g in core_groups.groups_of(db, b))


def may_find(db: Session, viewer_id: str, target_id: str) -> bool:
    """Teen protection for people search. Prefer the safety builder's helper when it exists; otherwise an adult
    finds a younger member only when they already share a group."""
    mod = safety("moderation.api")
    for name in ("can_discover", "can_contact", "can_request"):
        fn = getattr(mod, name, None) if mod else None
        if fn is None:
            continue
        try:
            out = fn(db, viewer_id, target_id)
        except Exception:  # noqa: BLE001 - the rule could not be evaluated: not findable (fail closed)
            log.warning("safety_check_failed check=search_may_find")
            return False
        return bool(out[0] if isinstance(out, tuple) else out)
    acct = lazy("account.api")
    if _flag(acct, "is_adult", db, viewer_id) and _flag(acct, "is_member", db, target_id) \
            and not _flag(acct, "is_adult", db, target_id):
        return shares_group(db, viewer_id, target_id)
    return True


def may_find_many(db: Session, viewer_id: str, target_ids: set[str]) -> set[str]:
    """`may_find` for many members in a fixed number of queries (moderation.api.requestable_ids); per member only
    when that batch is not offered."""
    mod = safety("moderation.api")
    fn = getattr(mod, "requestable_ids", None) if mod else None
    single = getattr(mod, "can_request", None) if mod else None
    # The batch is the same rule as moderation's own can_request; any other helper in front of it decides one by one.
    if fn is not None and getattr(single, "__module__", None) == mod.__name__ \
            and not any(getattr(mod, n, None) for n in ("can_discover", "can_contact")):
        try:
            return set(fn(db, viewer_id, target_ids))
        except Exception:  # noqa: BLE001 - the rule could not be evaluated: nobody is findable (fail closed)
            log.warning("safety_check_failed check=search_requestable_ids")
            return set()
    return {t for t in target_ids if may_find(db, viewer_id, t)}


def discoverable_by_email(db: Session, user_id: str) -> bool:
    """The member's own opt-in; missing setting or module means no."""
    acct = lazy("account.api")
    fn = getattr(acct, "privacy_prefs", None) if acct else None
    if fn is None:
        return False
    try:
        prefs = fn(db, user_id) or {}
    except Exception:  # noqa: BLE001
        return False
    val = prefs.get("discoverable_by_email") if isinstance(prefs, dict) else getattr(prefs, "discoverable_by_email", False)
    return val is True

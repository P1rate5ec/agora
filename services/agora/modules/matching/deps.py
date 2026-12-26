"""Lazy, failure-tolerant calls into other modules' api.py (they are built in parallel and may be missing).

Each helper returns a safe fallback when the other module is absent. Tests monkeypatch these helpers.
"""
from __future__ import annotations

import importlib
import logging
from typing import Any

from sqlalchemy.orm import Session

log = logging.getLogger("agora.matching")


def _api(module: str) -> Any | None:
    try:
        return importlib.import_module(f"agora.modules.{module}.api")
    except ImportError:
        return None


def get_profile(db: Session, user_id: str) -> dict | None:
    api = _api("profile")
    if api is None or not hasattr(api, "get_profile"):
        return None
    try:
        return api.get_profile(db, user_id)
    except Exception:
        log.exception("profile.get_profile failed")
        return None


def matchable_profile(db: Session, user_id: str) -> dict | None:
    """Fields the member lets matching use (not private). Fails closed: missing module or error -> None (no labels)."""
    api = _api("profile")
    if api is None or not hasattr(api, "matchable_profile"):
        return None
    try:
        return api.matchable_profile(db, user_id)
    except Exception:
        log.exception("profile.matchable_profile failed")
        return None


def overlap_profiles(db: Session, user_ids: set[str]) -> dict[str, dict]:
    """profile.api.listed_for_matches: the fields, methods and topics each adult lists for their matches or for everyone.
    Fails closed: nobody."""
    fn = getattr(_api("profile"), "listed_for_matches", None)
    if fn is None or not user_ids:
        return {}
    try:
        return fn(db, user_ids, ("fields", "methods", "topics"))
    except Exception:
        log.exception("profile.listed_for_matches failed")
        return {}


def hidden_from_matching(db: Session, user_id: str) -> bool:
    """Member marked every research field private. Fails closed: an error means hidden."""
    api = _api("profile")
    if api is None or not hasattr(api, "hidden_from_matching"):
        return False
    try:
        return bool(api.hidden_from_matching(db, user_id))
    except Exception:
        log.exception("profile.hidden_from_matching failed")
        return True


def public_profile_text(db: Session, user_id: str) -> str:
    api = _api("profile")
    if api is None or not hasattr(api, "public_profile_text"):
        return ""
    try:
        return api.public_profile_text(db, user_id) or ""
    except Exception:
        log.exception("profile.public_profile_text failed")
        return ""


def visible_profile(db: Session, user_id: str, viewer_id: str | None) -> dict | None:
    """The other's profile as `viewer_id` may see it (None viewer: a signed-out stranger). None means unknown (module
    missing or failing); explanations then name nothing (fail closed, audit N4)."""
    api = _api("profile")
    if api is None or not hasattr(api, "visible_profile"):
        return None
    try:
        return api.visible_profile(db, user_id, viewer_id) or {}
    except Exception:
        log.exception("profile.visible_profile failed")
        return None


def own(helper: Any) -> bool:
    """True while `helper` is this module's own function. A replaced helper (tests stand in for other modules this
    way) is then asked per member, so the batch helpers below never bypass it."""
    return getattr(helper, "__module__", None) == __name__


def visible_profiles(db: Session, user_ids: set[str], viewer_id: str | None) -> dict[str, dict | None]:
    """`visible_profile` for many members: profile.api.visible_cards (a fixed number of queries) when offered.
    A member the viewer may not see maps to {} (as visible_profile's None); a failure maps everyone to None."""
    api = _api("profile")
    fn = getattr(api, "visible_cards", None) if api is not None else None
    if fn is None or viewer_id is None or not own(visible_profile):
        return {uid: visible_profile(db, uid, viewer_id) for uid in user_ids}
    try:
        from agora.modules.profile.service import CONTENT_FIELDS

        got = fn(db, set(user_ids), viewer_id, tuple(f for f in CONTENT_FIELDS if f != "display_name"))
    except Exception:
        log.exception("profile.visible_cards failed")
        return dict.fromkeys(user_ids)
    return {uid: got.get(uid) or {} for uid in user_ids}


def pending_with(db: Session, user_id: str) -> set[str] | None:
    """Everyone with an open request to or from `user_id` (one query), or None when requests cannot say in one go."""
    api = _api("requests")
    fn = getattr(api, "pending_with", None) if api is not None else None
    return set(fn(db, user_id)) if fn is not None and own(has_pending) else None


def minor_ids(db: Session, user_ids: set[str]) -> set[str] | None:
    """The younger members among `user_ids` (one query), or None when moderation cannot say in one go."""
    api = _api("moderation")
    fn = getattr(api, "minor_ids", None) if api is not None else None
    return set(fn(db, user_ids)) if fn is not None else None


def works_for(db: Session, user_id: str) -> list[dict]:
    """The member's works. Fails closed on the flag: a work that does not say `unverified: False` counts as
    unverified (it may feed the vector, never co-authors or labels; see fingerprint.refresh)."""
    api = _api("integrations")
    if api is None or not hasattr(api, "works_for"):
        return []
    try:
        works = list(api.works_for(db, user_id) or [])
    except Exception:
        log.exception("integrations.works_for failed")
        return []
    return [{**w, "unverified": w.get("unverified") is not False} for w in works if isinstance(w, dict)]


def private_works(db: Session, user_id: str) -> list[dict]:
    """The member's private imports (their library, typed DOIs). For the member's own matching only: nothing from them
    may go into a label, a shown line or anything another member is ranked against. Fails closed: none."""
    api = _api("integrations")
    if api is None or not hasattr(api, "is_public_source"):
        return []
    try:
        works = api.works_for(db, user_id, include_private=True) or []
        return [w for w in works if not api.is_public_source(w.get("source"))]
    except Exception:
        log.exception("integrations.works_for failed")
        return []


def own_author_keys(db: Session, user_id: str) -> set[str] | None:
    """The member's own author keys from integrations (connection accounts + signed-in ORCID iD, normalised), or
    None when integrations cannot say (module missing or failing): fingerprint.own_keys then uses its heuristic."""
    api = _api("integrations")
    if api is None or not hasattr(api, "own_author_keys"):
        return None
    try:
        return {str(k) for k in api.own_author_keys(db, user_id) or ()}
    except Exception:
        log.exception("integrations.own_author_keys failed")
        return None


def own_author_keys_many(db: Session, user_ids: set[str]) -> dict[str, set[str] | None]:
    """`own_author_keys` for many members: integrations.api.own_author_keys_many when offered. A failure maps everyone
    to None (not known), like the single call."""
    fn = getattr(_api("integrations"), "own_author_keys_many", None)
    if fn is None or not own(own_author_keys):
        return {uid: own_author_keys(db, uid) for uid in user_ids}
    try:
        got = fn(db, user_ids)
    except Exception:
        log.exception("integrations.own_author_keys_many failed")
        return dict.fromkeys(user_ids)
    return {uid: {str(k) for k in got.get(uid) or ()} for uid in user_ids}


def blocked_ids(db: Session, user_id: str) -> set[str]:
    api = _api("moderation")
    if api is None or not hasattr(api, "blocked_ids"):
        return set()
    return set(api.blocked_ids(db, user_id) or ())


def reachable_ids(db: Session, user_ids: set[str]) -> set[str]:
    """moderation.api.reachable_ids: who may be shown at all (active, past the age check). Missing module
    (development only): everyone given. A failing check shows no one (fail closed)."""
    api = _api("moderation")
    if api is None or not hasattr(api, "reachable_ids"):
        return set(user_ids)
    try:
        return set(api.reachable_ids(db, user_ids) or ())
    except Exception:
        log.exception("moderation.reachable_ids failed")
        return set()


def searchable_ids(db: Session, user_ids: set[str]) -> set[str]:
    """Those of `user_ids` who may be found by a text lookup: everyone except members who turned "appear in search"
    off (account.api.hidden_from_search_ids, one query). Fails closed: a setting that cannot be read (module missing,
    too old, or failing) finds no one, never someone who opted out."""
    api = _api("account")
    fn = getattr(api, "hidden_from_search_ids", None) if api is not None else None
    if fn is None:
        log.error("safety_check_failed check=matching_search_opt_out")
        return set()
    try:
        return set(user_ids) - set(fn(db, set(user_ids)))
    except Exception:
        log.exception("safety_check_failed check=matching_search_opt_out")
        return set()


def is_blocked(db: Session, a: str, b: str) -> bool:
    api = _api("moderation")
    if api is None or not hasattr(api, "is_blocked"):
        return False
    return bool(api.is_blocked(db, a, b))


def connected_or_pending(db: Session, user_id: str) -> set[str]:
    """Accepted connections of `user_id` (pending requests are checked per pair with `has_pending`)."""
    api = _api("requests")
    if api is None or not hasattr(api, "connections_of"):
        return set()
    return set(api.connections_of(db, user_id) or ())


def has_pending(db: Session, a: str, b: str) -> bool:
    """An open connect request between a and b, in either direction. requests.api.has_pending already checks both
    directions in one query; asking twice doubled this per-candidate query in every suggestions call."""
    api = _api("requests")
    if api is None or not hasattr(api, "has_pending"):
        return False
    return bool(api.has_pending(db, a, b))


def are_connected(db: Session, a: str, b: str) -> bool:
    api = _api("requests")
    if api is None or not hasattr(api, "are_connected"):
        return False
    return bool(api.are_connected(db, a, b))


def is_minor(db: Session, user_id: str) -> bool:
    """Younger member (moderation.api.is_minor, built on account.api). Missing module: False."""
    api = _api("moderation")
    if api is None or not hasattr(api, "is_minor"):
        return False
    return bool(api.is_minor(db, user_id))


def teen_pair_allowed(db: Session, a: str, b: str) -> bool:
    """False when exactly one of a, b is a younger member and they share no group (and are not connected)."""
    api = _api("moderation")
    if api is None or not hasattr(api, "teen_pair_allowed"):
        return True
    return bool(api.teen_pair_allowed(db, a, b))

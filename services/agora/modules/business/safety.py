"""Input guards: moderation, one-line text, website links, look-alike organisation names, row locks."""
from __future__ import annotations

import re
import unicodedata
from datetime import UTC, datetime
from urllib.parse import urlsplit

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict
from agora.core.models import User

from .models import BusinessOrg, BusinessSeat


def aware(dt: datetime | None) -> datetime | None:
    return dt if dt is None or dt.tzinfo else dt.replace(tzinfo=UTC)


def check_text(*texts: str) -> None:
    """Run text through moderation. Refuses when the check cannot run."""
    try:
        from agora.modules.moderation import api as mod
    except ImportError as exc:
        raise HTTPException(status_code=503, detail="the safety check is unavailable; try again later") from exc
    for t in texts:
        if t:
            ok, reasons = mod.check_text(t)
            if not ok:
                from agora.modules.moderation.api import plain_reasons

                raise BadRequest("text not allowed: " + plain_reasons(reasons))


def one_line(value: str, what: str) -> str:
    """A single-line field: no control, direction-override or invisible characters."""
    value = (value or "").strip()
    if any(unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp") for c in value):
        raise BadRequest(f"{what} has characters that are not allowed")
    return value


def clean_website(value: str) -> str:
    """"" or an ordinary public http(s) link. Anything else (javascript:, data:, logins, bare hosts) is refused."""
    value = (value or "").strip()
    if not value:
        return ""
    bad = BadRequest("enter a website address such as https://example.org")
    if any(c.isspace() or not c.isprintable() for c in value) or "\\" in value:
        raise bad
    if "://" not in value:
        if ":" in value.split("/")[0]:
            raise bad
        value = f"https://{value}"
    try:
        parts = urlsplit(value)
        host = parts.hostname or ""
        parts.port  # noqa: B018 - raises on a bad port
    except ValueError as exc:
        raise bad from exc
    if (parts.scheme.lower() not in ("http", "https") or parts.username is not None or parts.password is not None
            or not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)*\.([a-z]{2,}|xn--[a-z0-9-]+)", host)):
        raise bad
    return value


# Letters and digits that read like Latin ones.
_LOOKALIKE = str.maketrans({
    "а": "a", "в": "b", "е": "e", "к": "k", "м": "m", "н": "h", "о": "o", "р": "p", "с": "c", "т": "t", "у": "y",
    "х": "x", "і": "i", "ј": "j", "ѕ": "s", "ԁ": "d", "ɡ": "g", "ο": "o", "α": "a", "ρ": "p", "ν": "v", "ι": "i",
    "κ": "k", "τ": "t", "υ": "u", "χ": "x", "ε": "e", "ı": "i", "0": "o", "1": "l", "5": "s", "|": "l",
})
_SUFFIXES = {"inc", "ltd", "llc", "corp", "gmbh", "co", "limited", "incorporated"}
RESERVED = ("agorastaff", "agorateam", "agorasupport", "agoraofficial", "agora", "agoraadmin", "agoraverified")


def name_skeleton(name: str) -> str:
    """What a name looks like to a reader: accents, punctuation, legal suffixes and look-alike letters removed."""
    s = unicodedata.normalize("NFKD", unicodedata.normalize("NFKC", name).casefold())
    s = "".join(c for c in s if not unicodedata.combining(c)).translate(_LOOKALIKE)
    words = [w for w in re.split(r"[^\w]+|_", s) if w]
    while len(words) > 1 and words[-1] in _SUFFIXES:
        words.pop()
    return "".join(words).replace("rn", "m").replace("vv", "w").replace("i", "l")


def check_name(db: Session, name: str, user_id: str, org_id: str | None = None) -> str:
    name = one_line(name, "the name")
    skeleton = name_skeleton(name)
    if len(name) < 2 or not skeleton:
        raise BadRequest("give the organisation a name")
    if skeleton in {name_skeleton(r) for r in RESERVED}:
        raise BadRequest("that name is reserved")
    scripts = {unicodedata.name(c, "").split(" ")[0] for c in name if c.isalpha()}
    if len(scripts & {"LATIN", "CYRILLIC", "GREEK"}) > 1:
        raise BadRequest("use one alphabet in the name")
    mine = set(db.scalars(select(BusinessSeat.org_id).where(BusinessSeat.user_id == user_id,
                                                           BusinessSeat.role == "owner")))
    for other_id, other in db.execute(select(BusinessOrg.id, BusinessOrg.name)):
        if other_id != org_id and other_id not in mine and name_skeleton(other) == skeleton:
            raise Conflict("another organisation already uses that name, or one that looks like it")
    return name


def lock_org(db: Session, org_id: str) -> BusinessOrg | None:
    """Row lock (Postgres): serialises quota, seat and brief-limit checks for one organisation."""
    return db.execute(select(BusinessOrg).where(BusinessOrg.id == org_id).with_for_update()
                      .execution_options(populate_existing=True)).scalar_one_or_none()


def lock_user(db: Session, user_id: str) -> None:
    db.execute(select(User.id).where(User.id == user_id).with_for_update())


def blocked(db: Session, a: str, b: str) -> bool:
    """True when either blocked the other, or when that cannot be checked."""
    try:
        from agora.modules.moderation import api as mod
        return mod.is_blocked(db, a, b)
    except Exception:  # noqa: BLE001 - fail closed
        return True


def allow(db: Session, user_id: str, action: str, limit: int, per_seconds: int) -> None:
    try:
        from agora.modules.moderation import api as mod
    except ImportError:
        return
    if not mod.allow_action(db, user_id, action, limit, per_seconds):
        raise HTTPException(status_code=429, detail="you have done this many times today; try again tomorrow")

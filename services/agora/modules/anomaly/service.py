"""Anomaly Drawer entries: log, read, change, delete. Comparing and introducing live in `matches.py`.

`server` entries keep the member's words here. For `hash_only` entries the browser sends `signature` (scrambled words,
direction, size, numbers), a fingerprint of the member's own copy and a label; the sentences never arrive."""
from __future__ import annotations

import hashlib
import json
import logging
import random
import re
from datetime import datetime, timedelta
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core import embeddings
from agora.core.groups import is_member
from agora.core.ids import utcnow

from . import compare, normalise
from . import signature as sg
from .models import AnomalyEntry

log = logging.getLogger("agora.anomaly")

DESCRIPTOR = ("system", "method", "quantity", "other_names", "conditions", "expected", "observed", "magnitude", "direction")
REQUIRED = {"system": "what you studied", "method": "how you measured it", "quantity": "what you measured",
            "direction": "which way it went", "expected": "what you expected", "observed": "what you saw"}
MIN_STORY_WORDS = 3  # specific words in "what you saw" and "the conditions" together
MAX_ENTRIES_PER_DAY = 5  # new entries and rewritten ones together
MAX_ENTRIES_PER_MONTH = 40  # deleted ones count too
WAIT_DAYS = 3  # an entry is compared for the first time 3 to 7 days after it was written (`match_after`)
WAIT_SPREAD_DAYS = 4
THIN = "This is too general to compare. "


def aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=utcnow().tzinfo)


def match_after(e: AnomalyEntry) -> datetime:
    return aware(e.match_after) if e.match_after else aware(e.created_at) + timedelta(days=WAIT_DAYS + WAIT_SPREAD_DAYS)


def _next_match_after() -> datetime:
    """A random moment, so that when a match arrives says nothing about when the other person wrote."""
    seconds = random.SystemRandom().randrange(WAIT_SPREAD_DAYS * 86400)
    return utcnow() + timedelta(days=WAIT_DAYS, seconds=seconds)


def _limits(db: Session, user_id: str) -> None:
    from agora.modules.moderation import api as moderation

    since = utcnow() - timedelta(days=30)
    n = db.execute(select(func.count()).select_from(AnomalyEntry).where(
        AnomalyEntry.creator_id == user_id, AnomalyEntry.created_at > since)).scalar_one()
    if n >= MAX_ENTRIES_PER_MONTH or not moderation.allow_action(db, user_id, "anomaly.log", MAX_ENTRIES_PER_DAY, 86400):
        raise HTTPException(status_code=429, detail="You have logged as many results as we allow for now. Please try again tomorrow.")


# ---- what is stored -----------------------------------------------------------------------------------------------

def _clean(data: dict[str, Any]) -> dict[str, str]:
    fields = {k: (data.get(k) or "").strip() for k in DESCRIPTOR}
    missing = [words for k, words in REQUIRED.items() if not fields[k]]
    if missing:
        raise ValueError(f"Please fill in {', '.join(missing)}.")
    fields["direction"] = sg.direction_of(fields["direction"])
    return fields


def _check_enough(s: sg.Signature) -> None:
    """Below this an entry would be compared on next to nothing."""
    if not s.words["system"]:
        raise ValueError(THIN + "Name what you studied more exactly, for example the species, material or program.")
    if not s.words["quantity"]:
        raise ValueError(THIN + "Name what you measured more exactly, for example \"root growth rate\".")
    if len(s.words["observed"] | s.words["conditions"]) < MIN_STORY_WORDS:
        raise ValueError(THIN + "Say a little more about what you saw and the conditions.")


def sealed_text(user_id: str, fields: dict[str, Any], free_text: str | None) -> str:
    """The exact text whose SHA-256 is sealed for `server` entries. Part of the member's export, so they can prove it."""
    return json.dumps({**{k: fields.get(k) or "" for k in DESCRIPTOR}, "free_text": free_text or "", "creator": user_id},
                      sort_keys=True, ensure_ascii=False)


def _fields(e: AnomalyEntry) -> dict[str, Any]:
    return {k: getattr(e, k) or "" for k in DESCRIPTOR}


def signature_of(e: AnomalyEntry) -> sg.Signature | None:
    """None = cannot be compared (a scrambled entry made with older word lists)."""
    return sg.from_json(e.signature or {}) if e.mode == "hash_only" else sg.build(_fields(e))


def _fill(db: Session, e: AnomalyEntry, data: dict[str, Any]) -> None:
    """Checks and stores what the entry says; anything derived from the old content is dropped."""
    e.vector = e.embedder = None
    if e.mode == "hash_only":
        sig, sha = data.get("signature"), (data.get("sha256") or "").lower()
        if not sig or not re.fullmatch(r"[0-9a-f]{64}", sha):
            raise ValueError("Something is missing from the private entry. Please reload the page and try again.")
        parsed = sg.from_json(sig)
        if parsed is None:
            raise ValueError("Agora was updated. Please reload the page and try again.")
        _check_enough(parsed)
        e.signature, e.sha256 = sg.to_json(parsed), sha
        if data.get("vector"):
            mid = compare.model_id(embeddings.get_embedder())
            if not mid or data.get("embedder") != mid or len(data["vector"]) != embeddings.get_embedder().dim:
                raise ValueError("That embedding was not made with the model Agora uses.")
            e.vector, e.embedder = data["vector"], mid
    else:
        fields = _clean(data)
        _check_enough(sg.build(fields))
        for k, v in fields.items():
            setattr(e, k, v or None)
        e.sha256 = hashlib.sha256(sealed_text(e.creator_id, fields, e.free_text).encode()).hexdigest()
    e.match_after = _next_match_after()


def _seal(db: Session, e: AnomalyEntry) -> None:
    """A timestamp for the fingerprint, when the seal feature is on. Without it the entry has only our own date."""
    e.seal_id = None
    try:
        from agora.modules.seal import api as seal

        with db.begin_nested():
            e.seal_id = seal.seal_hash(db, e.creator_id, e.sha256, "anomaly_entry", {"anomaly_entry_id": e.id})["seal_id"]
    except Exception as exc:  # noqa: BLE001 - logging a result must work with seals switched off
        log.info("anomaly entry not sealed: %s", type(exc).__name__)
    db.flush()


def _group_ok(db: Session, group_id: str | None, user_id: str) -> None:
    if group_id and not is_member(db, group_id, user_id):
        raise HTTPException(status_code=403, detail="You are not a member of this group.")


def create(db: Session, user_id: str, data: dict[str, Any]) -> AnomalyEntry:
    """Never compares: that happens days later in the worker, so the answer cannot say whether anything matched."""
    _group_ok(db, data.get("group_id"), user_id)
    e = AnomalyEntry(creator_id=user_id, group_id=data.get("group_id"), mode=data.get("mode") or "server",
                     label=(data.get("label") or "").strip() or None, tags=[str(t).strip()[:40] for t in data.get("tags") or []],
                     free_text=(data.get("free_text") or "").strip() or None if data.get("mode") != "hash_only" else None,
                     seek_match=data.get("seek_match", True), compare_meaning=bool(data.get("compare_meaning")), sha256="")
    _fill(db, e, data)
    _limits(db, user_id)
    db.add(e)
    db.flush()
    _seal(db, e)
    return e


def update(db: Session, e: AnomalyEntry, data: dict[str, Any]) -> AnomalyEntry:
    """`data` holds only what the member changed. New facts start the waiting time again and end this entry's matches."""
    from . import matches

    if "group_id" in data:
        _group_ok(db, data["group_id"], e.creator_id)
        e.group_id = data["group_id"] or None
    if "label" in data:
        e.label = (data["label"] or "").strip() or None
    notes = "free_text" in data and e.mode == "server" and ((data["free_text"] or "").strip() or None) != e.free_text
    if notes:
        e.free_text = (data["free_text"] or "").strip() or None
    facts = data.get("signature") is not None if e.mode == "hash_only" else any(
        k in data and (data[k] or "").strip() != _fields(e)[k] for k in DESCRIPTOR)
    if facts:
        _limits(db, e.creator_id)
        _fill(db, e, data if e.mode == "hash_only" else {**_fields(e), **data})
        matches.leave_all(db, e)
    elif notes:
        e.sha256 = hashlib.sha256(sealed_text(e.creator_id, _fields(e), e.free_text).encode()).hexdigest()
    if "compare_meaning" in data:
        e.compare_meaning = bool(data["compare_meaning"])
        if not e.compare_meaning:
            e.vector = e.embedder = None
    if data.get("seek_match") is not None:
        e.seek_match = data["seek_match"]
        if not e.seek_match:
            matches.leave_all(db, e)
    if facts or notes:
        _seal(db, e)
    db.flush()
    return e


def delete(db: Session, e: AnomalyEntry) -> None:
    """Content removed; the seal (a bare hash) remains as evidence of priority."""
    from . import matches

    matches.leave_all(db, e)
    e.status = "deleted"
    for k in (*DESCRIPTOR, "free_text", "label", "signature", "vector", "embedder"):
        setattr(e, k, None)
    e.tags = []
    db.flush()


# ---- what is shown ------------------------------------------------------------------------------------------------

def can_view(db: Session, entry: AnomalyEntry, user_id: str) -> bool:
    return entry.creator_id == user_id or bool(entry.group_id and is_member(db, entry.group_id, user_id))


def hints(e: AnomalyEntry) -> list[str]:
    """What the matcher could not read, in plain words, for the person who wrote it."""
    if e.mode == "hash_only":
        return []
    out = []
    points = normalise.meaning(normalise.numbers(normalise.fold(e.observed or ""))[1])[1]
    if {"up": -1, "down": 1}.get(e.direction or "") == points:
        chosen, read = ("higher", "lower") if e.direction == "up" else ("lower", "higher")
        out.append(f"You chose \"{chosen}\", but the description sounds like \"{read}\". We compare using your choice.")
    if e.magnitude and not sg.size_of(e.magnitude, "", e.direction or ""):
        out.append("We could not read the size. Write it like \"2 times\", \"30%\" or \"15 mmHg\" and it will be compared too.")
    if e.direction == "other":
        out.append("\"Something else\" is only compared with other entries that say the same. Pick a direction if one fits.")
    return out


def _sealed_at(db: Session, e: AnomalyEntry) -> str | None:
    if not e.seal_id:
        return None
    try:
        from agora.modules.seal import api as seal

        s = seal.get_seal(db, e.seal_id)
        return s["created_at"] if s else None
    except Exception:  # noqa: BLE001 - seals switched off since
        return None


def entry_dict(db: Session, e: AnomalyEntry, viewer: str) -> dict[str, Any]:
    mine = e.creator_id == viewer
    d: dict[str, Any] = {
        "id": e.id, "mine": mine, "group_id": e.group_id, "mode": e.mode, "label": e.label, "status": e.status,
        **{k: getattr(e, k) for k in DESCRIPTOR}, "free_text": e.free_text, "tags": e.tags or [], "sha256": e.sha256,
        "created_at": e.created_at.isoformat(), "updated_at": e.updated_at.isoformat(), "sealed_at": _sealed_at(db, e),
        "author_name": None}
    if not mine:
        from agora.core.models import User

        u = db.get(User, e.creator_id)
        return {**d, "free_text": None, "author_name": u.display_name if u else None}  # the notes are the author's own
    comparable = signature_of(e) is not None
    d["seek_match"], d["compare_meaning"], d["hints"] = e.seek_match, e.compare_meaning, hints(e)
    d["comparing"] = ("off" if not e.seek_match else "outdated" if not comparable
                      else "waiting" if match_after(e) > utcnow() else "on")
    return d


def options(db: Session) -> dict[str, Any]:
    """What the form offers. `meaning`: a language model on Agora's own servers with a measured threshold is running."""
    return {"directions": list(sg.DIRECTIONS), "meaning": compare.meaning_min(compare.model_id(embeddings.get_embedder())) is not None,
            "wait_days": [WAIT_DAYS, WAIT_DAYS + WAIT_SPREAD_DAYS], "max_per_day": MAX_ENTRIES_PER_DAY,
            "signature_version": sg.VERSION}

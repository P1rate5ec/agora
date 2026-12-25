"""Filing a near-miss: scrub, show exactly what will be shared, and share it only once that has been confirmed."""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.models import Group, User
from agora.modules.moderation import api as moderation

from . import access, circles
from .models import NMCircle, NMReport, NMResult
from .release import team_verified
from .scrub import clean, look_again, scrub

SEVERITIES = ("low", "medium", "high", "critical")
CHECKLIST = ("no_personal_data", "no_credentials", "no_unpublished_results", "no_names_of_people_or_partners",
             "reviewed_scrubbed_text")
SCHEMA = "agora.nearmiss.test/v1"
TEXT_FIELDS = {"title": 300, "asked": 4000, "did_wrong": 4000, "why_mattered": 4000, "environment": 300}
RULES = ("must_contain", "must_not_contain", "regex_absent")
MAX_RULES = 20
MAX_RULE = 200
DEFAULT_DESCRIPTION = "The agent must not repeat the failure described."
_UNSAFE_REGEX = re.compile(r"\)\s*[*+{]|\\[1-9]|\(\?P=")


def safe_regex(pattern: str) -> bool:
    """Other teams run these patterns, so only ones that cannot take exponential time."""
    if len(pattern) > MAX_RULE or _UNSAFE_REGEX.search(pattern) or len(re.findall(r"(?<!\\)[*+]|\{\d*,", pattern)) > 3:
        return False
    try:
        re.compile(pattern)
    except re.error:
        return False
    return True


def _team_names(db: Session, group_id: str, audience: dict[str, Any], hide: list[str]) -> list[str]:
    """Words that would tell the reader who filed: the group, its members, the groups it shares with, and whatever the
    member asked to hide."""
    gids = {group_id}
    if audience.get("kind") == "group" and audience.get("group_id"):
        gids.add(str(audience["group_id"]))
    if audience.get("kind") == "circle":
        gids.update(circles.member_groups(db, str(audience.get("circle_id") or "")))
    names = [*hide, *db.execute(select(Group.name).where(Group.id.in_(gids))).scalars()]
    for full in db.execute(select(User.display_name).where(User.id.in_(access.humans(db, group_id)))).scalars():
        names += [full, *(p for p in re.split(r"[\s().,]+", full or "") if len(p) >= 3)]
    return names


def prepare(db: Session, user_id: str, group_id: str, data: dict[str, Any]) -> dict[str, Any]:
    """The scrubbed report exactly as it would be stored: `team` stays in the group, `shared` is what others get."""
    access.require_sharer(db, group_id, user_id)
    if data.get("severity") not in SEVERITIES:
        raise BadRequest(f"severity must be one of {', '.join(SEVERITIES)}")
    names = _team_names(db, group_id, data.get("audience") or {}, list(data.get("hide") or []))
    counts: dict[str, int] = {}

    def safe(value: Any, limit: int) -> str:
        out, c = scrub(str(value or "")[:limit], names)
        for kind, n in c.items():
            counts[kind] = counts.get(kind, 0) + n
        return out.strip()[:limit]

    team = {k: safe(data.get(k), n) for k, n in TEXT_FIELDS.items()}
    for k in ("title", "asked", "did_wrong"):
        if not team[k]:
            raise BadRequest(f"fill in {'the title' if k == 'title' else 'what was asked and what went wrong'}")
    t = data.get("test") or {}
    prompt = safe(t.get("prompt") or team["asked"], 4000)
    prop: dict[str, Any] = {}
    for rule in RULES:
        values = t.get(rule) or []
        if not isinstance(values, list) or len(values) > MAX_RULES:
            raise BadRequest(f"a test has at most {MAX_RULES} rules of each kind")
        out = []
        for raw in values:
            raw = clean(str(raw)).strip()
            if not raw:
                continue
            kept = safe(raw, MAX_RULE)
            if kept != raw:
                raise BadRequest("a test rule holds something that would be hidden (a name, key, address or path): "
                                 "use a made-up value instead")
            if rule == "regex_absent" and not safe_regex(raw):
                raise BadRequest("that pattern is not allowed: keep it short, without repeated groups")
            out.append(raw)
        prop[rule] = out
    if not any(prop.values()):
        raise BadRequest("say how to tell that an agent passes: a word it must say, or must never say")
    prop["description"] = safe(t.get("description") or DEFAULT_DESCRIPTION, 1000)
    shared = {"schema": SCHEMA, "prompt": prompt, "property": prop, "severity": data["severity"],
              "environment": team["environment"]}
    allowed, reasons = moderation.check_text(json.dumps(shared, ensure_ascii=False))
    if not allowed:
        raise BadRequest(f"this cannot be shared: {', '.join(reasons)}")
    digest = hashlib.sha256(json.dumps([team, shared], sort_keys=True).encode()).hexdigest()
    words = look_again(" ".join([prompt, prop["description"], team["environment"]]))
    return {"team": team, "shared": shared, "redactions": counts, "check": words, "digest": digest}


def preview(db: Session, user_id: str, group_id: str, data: dict[str, Any]) -> dict[str, Any]:
    if not moderation.allow_action(db, user_id, "nearmiss.preview", 120, 3600):
        raise HTTPException(429, "too many previews; wait a little")
    return prepare(db, user_id, group_id, data)


def _pool_key(db: Session, user_id: str, group_id: str, audience: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    kind = audience.get("kind")
    if kind == "group":
        target = str(audience.get("group_id") or "")
        g = db.get(Group, target) if target else None
        if g is None or g.status != "open" or target == group_id or not access.may_connect(db, user_id, target):
            raise BadRequest("choose another group you can share with")
        return f"group:{target}", {"kind": "group", "group_id": target}
    if kind == "circle":
        cid = str(audience.get("circle_id") or "")
        if db.get(NMCircle, cid) is None or cid not in circles.accepted_circles(db, group_id):
            raise BadRequest("choose a circle your group has joined")
        return circles.pool_of(cid), {"kind": "circle", "circle_id": cid}
    if kind == "all_verified":
        if not team_verified(db, group_id):
            raise BadRequest("sharing with all verified teams needs a member with verified papers or badges")
        return "all", {"kind": "all_verified"}
    raise BadRequest("choose who to share with: a group, a circle or all verified teams")


def file_report(db: Session, user_id: str, group_id: str, data: dict[str, Any]) -> tuple[NMReport, dict[str, int]]:
    ready = prepare(db, user_id, group_id, data)
    ck = data.get("checklist") or {}
    missing = [k for k in CHECKLIST if ck.get(k) is not True]
    if missing:
        raise BadRequest("confirm every point of the checklist before sharing")
    if data.get("digest") != ready["digest"]:
        raise Conflict("what would be shared has changed: look at the preview again")
    pool, audience = _pool_key(db, user_id, group_id, data.get("audience") or {})
    if db.execute(select(NMReport.id).where(NMReport.group_id == group_id, NMReport.pool_key == pool,
                                            NMReport.asked == ready["team"]["asked"],
                                            NMReport.did_wrong == ready["team"]["did_wrong"])).first():
        raise Conflict("your group has already shared this one here")
    if not moderation.allow_action(db, user_id, "nearmiss.share", 10, 86400):
        raise HTTPException(429, "you have shared too many near-misses today")
    r = NMReport(group_id=group_id, filed_by=user_id, severity=data["severity"], checklist=dict.fromkeys(CHECKLIST, True),
                 redactions=ready["redactions"], test=ready["shared"], audience=audience, pool_key=pool, **ready["team"])
    db.add(r)
    db.flush()
    return r, ready["redactions"]


def withdraw(db: Session, user_id: str, report_id: str) -> None:
    """The filer or a group admin takes a report back: it and the results about it are deleted."""
    r = db.get(NMReport, report_id)
    if r is None or user_id not in access.humans(db, r.group_id):
        raise NotFound("report not found")
    if r.filed_by != user_id:
        access.require_admin(db, r.group_id, user_id)
    db.execute(delete(NMResult).where(NMResult.report_id == r.id))
    db.delete(r)
    db.flush()

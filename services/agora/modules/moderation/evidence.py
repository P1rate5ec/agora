"""Evidence kept before a deletion, for serious reports only. Off unless the operator turns it on (AGORA_EVIDENCE_HOLD=on).

When a moderator removes reported content, a member's account is erased, or a caller is about to delete a reported item
(`before_delete`), and the report is serious (AGORA_EVIDENCE_REASONS) and still open, a small copy is kept first: the
reported item, when it was written, and who the account belonged to. Nothing else about the member, nothing about other
people in the conversation, and never who reported it.

- Encrypted at rest (core.crypto), apart from the ids and dates needed to find and delete it.
- Staff list it without its content. Opening one takes an admin, a written reason (and a second approval where break-glass
  asks for two people); every opening is logged in the same transaction, so there is no reading without a log entry.
- It deletes itself after AGORA_EVIDENCE_DAYS. An admin may set a later end, with a reason, for a request from the police or a
  court, up to a year after it was kept. Staff cannot delete it early or change it.
- A failure to reach the chat or feed service never stops an account erasure: what is known is kept and the gap is
  recorded. For a removal the moderator is asked to try again, or to go on without a copy. A member's own deletion always
  goes through, whatever happens to the copy.
- For a serious report, "who looked at my data" lists the keeping and opening of a copy only once the copy has expired
  (`held_back`). The staff log and the public counts show them at once.
Callers own the transaction.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from agora.core.bridge import get_chat_bridge, get_social_bridge
from agora.core.crypto import open_secret, seal_secret
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.models import Group, User

from . import settings
from .models import Evidence, Report

log = logging.getLogger("agora.moderation.evidence")

KEPT, GONE, UNREACHABLE, NOT_KEPT = "kept", "gone", "unreachable", "not_supported"
TEXT_MAX = 20000


class Unreachable(Exception):
    """The service that holds the content did not answer."""


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt is not None else None


def _aware(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt


# ---- reading the reported item
def _chat_message(message_id: str) -> dict[str, Any] | None:
    chat = get_chat_bridge()
    one, after = getattr(chat, "get_message", None), getattr(chat, "messages_after", None)
    if one is not None:
        m = one(message_id)
    elif after is not None and message_id.isdigit():
        m = next((x for x in after(str(int(message_id) - 1), 1) if str(x.get("id")) == message_id), None)
        if m is None:  # deleted, or in a conversation the bridge cannot see: this call cannot tell which
            return {"state": NOT_KEPT}
    else:
        return {"state": NOT_KEPT}
    if not m:
        return None
    return {"text": str(m.get("content") or ""), "written_at": m.get("timestamp"), "sender": str(m.get("sender_id") or "")}


def _feed_post(status_id: str) -> dict[str, Any] | None:
    s = get_social_bridge().get_status(status_id)
    if not s:
        return None
    sender = s.get("account_id") or (s.get("account") or {}).get("id") or ""
    return {"text": str(s.get("text") or ""), "written_at": s.get("created_at"), "visibility": s.get("visibility"),
            "attachments": len(s.get("media") or s.get("media_attachments") or []), "sender": str(sender)}


def _forum(db: Session, kind: str, target_id: str) -> dict[str, Any] | None:
    from agora.modules.questions import api as questions

    author = questions.author_of(db, kind, target_id)
    if author is None:
        return None
    mine = questions.export_user_data(db, author)["questions" if kind == "question" else "posts"]
    row = next((r for r in mine if r["id"] == target_id), None)
    return row and {"title": row.get("title"), "text": row.get("body") or "", "written_at": row.get("created_at")}


def _profile(db: Session, user_id: str) -> dict[str, Any] | None:
    from agora.modules.profile import api as profile

    row = profile.get_profile(db, user_id)
    return row and {"text": str(row.get("bio") or "")}


def _written(db: Session, kind: str, target_id: str) -> dict[str, Any] | None:
    """Anything a module lists in its reportable.py."""
    from . import content

    hit = content.find(db, kind, target_id)
    if hit is None or hit[1] is None:
        return None
    return {"text": "\n".join(f"{w['name']}: {w['text']}" for w in content.words(db, *hit)),
            "written_at": _iso(getattr(hit[1], "created_at", None))}


def read_item(db: Session, kind: str, target_id: str) -> dict[str, Any]:
    """{"state", ...}. Raises Unreachable when the service holding it does not answer."""
    found: dict[str, Any] | None
    try:
        if kind == "chat_message":
            found = _chat_message(target_id)
        elif kind == "feed_status":
            found = _feed_post(target_id)
        elif kind in ("question", "question_post"):
            found = _forum(db, kind, target_id)
        elif kind in ("user", "profile"):
            found = _profile(db, target_id)
        elif kind == "group":
            g = db.get(Group, target_id)
            found = {"title": g.name, "text": g.description} if g is not None else None
        else:
            found = _written(db, kind, target_id)
            if found is None and kind != "content":
                return {"state": NOT_KEPT}
    except Exception as exc:
        log.warning("evidence: reading a %s failed (%s)", kind, type(exc).__name__)
        raise Unreachable(kind) from exc
    if not found:
        return {"state": GONE}
    out = {"state": KEPT, **found}
    if "text" in out:
        out["text"] = out["text"][:TEXT_MAX]
    return out


# ---- keeping
def serious(rep: Report) -> bool:
    return rep.reason in settings.evidence_reasons()


def for_report(db: Session, report_id: str) -> Evidence | None:
    return db.scalar(select(Evidence).where(Evidence.report_id == report_id))


def _account(user: User | None) -> dict[str, Any] | None:
    if user is None or user.status == "deleted" and not user.email:
        return None
    return {"user_id": user.id, "name": user.display_name, "email": user.email, "joined_at": _iso(user.created_at),
            "chat_id": user.zulip_user_id, "feed_id": user.mastodon_account_id}


def store(db: Session, rep: Report, trigger: str, actor_id: str, item: dict[str, Any],
          image: tuple[bytes, str] | None = None, digest: str | None = None) -> Evidence:
    """One copy per report. `image` = (bytes, type) of an upload held by the image check."""
    from . import service

    now = utcnow()
    user = db.get(User, rep.target_user_id) if rep.target_user_id else None
    record: dict[str, Any] = {
        "report": {"id": rep.id, "kind": rep.target_kind, "target_id": rep.target_id, "reason": rep.reason,
                   "details": rep.details, "reported_at": _iso(rep.created_at)},
        "account": _account(user), "item": item, "kept_at": _iso(now)}
    if image is not None:
        record["image"] = {"type": image[1], "size": len(image[0]), "sha256": hashlib.sha256(image[0]).hexdigest(),
                           "data": base64.b64encode(image[0]).decode()}
    row = Evidence(report_id=rep.id, target_kind=rep.target_kind, target_id=rep.target_id, user_id=rep.target_user_id,
                   trigger=trigger, item_state=str(item.get("state") or KEPT), digest=digest, sealed=seal_secret(json.dumps(record)),
                   expires_at=now + timedelta(days=settings.evidence_days()))
    db.add(row)
    db.flush()
    service.audit(db, actor_id, "evidence.kept", "evidence", row.id,
                  {"report_id": rep.id, "trigger": trigger, "item": row.item_state, "until": _iso(row.expires_at)})
    return row


def _open_serious(db: Session, *where: Any) -> Iterable[Report]:
    return db.scalars(select(Report).where(Report.status != "resolved", Report.source != "staff",
                                           Report.reason.in_(settings.evidence_reasons()), *where)).all()


def on_removal(db: Session, rep: Report, actor_id: str, without_copy: bool = False) -> Evidence | None:
    """Before a moderator's `remove_content` is carried out. Counts every open serious report about the same content, so
    removing it through another report (spam, say) keeps the copy too."""
    if not settings.evidence_on():
        return None
    about = ([rep] if serious(rep) else []) + [r for r in _open_serious(
        db, Report.target_kind == rep.target_kind, Report.target_id == rep.target_id) if r.id != rep.id]
    if not about or any(for_report(db, r.id) is not None for r in about):
        return None
    try:
        item = read_item(db, rep.target_kind, rep.target_id)
    except Unreachable:
        if not without_copy:
            raise Conflict("the reported content could not be copied for the evidence record, so nothing was removed; "
                           "try again in a minute, or remove it without a copy") from None
        item = {"state": UNREACHABLE}
    return store(db, about[0], "content_removed", actor_id, item)


def _keep_or_note(db: Session, rep: Report, trigger: str, known: dict[str, Any] | None = None) -> Evidence | None:
    if for_report(db, rep.id) is not None:
        return None
    try:
        item = ({"state": KEPT, **known, "text": str(known.get("text") or "")[:TEXT_MAX]} if known is not None
                else read_item(db, rep.target_kind, rep.target_id))
    except Unreachable:
        item = {"state": UNREACHABLE}
    return store(db, rep, trigger, "system", item)


def on_erasure(db: Session, user_id: str) -> int:
    """`user.deleted`, before anything of the account is erased. A chat report names no confirmed author, only what the
    reporter claimed: it counts only when the chat service confirms this member wrote the message."""
    if not settings.evidence_on():
        return 0
    user = db.get(User, user_id)
    kept = 0
    for rep in _open_serious(db, or_(Report.target_user_id == user_id,
                                     Report.target_user_id.is_(None) & (Report.claimed_user_id == user_id))):
        if rep.target_user_id is None:
            try:
                sender = read_item(db, rep.target_kind, rep.target_id).get("sender")
            except Unreachable:
                continue
            if user is None or not sender or sender != user.zulip_user_id:
                continue
            rep.target_user_id, rep.target_set_by = user_id, "system"
        kept += _keep_or_note(db, rep, "account_erased") is not None
    return kept


def before_delete(db: Session, kind: str, target_id: str, trigger: str = "member_deleted",
                  item: dict[str, Any] | None = None) -> int:
    """For modules in which members delete their own content: call before the item is gone. No open serious report about
    it: nothing is read or kept. Never raises (each copy has its own savepoint); a member may always delete. `item`: what
    the caller already holds ({"text", "written_at", "sender"}), so that it is not read again."""
    if not settings.evidence_on():
        return 0
    kept = 0
    try:
        for rep in _open_serious(db, Report.target_kind == kind, Report.target_id == target_id):
            with db.begin_nested():
                kept += _keep_or_note(db, rep, trigger, item) is not None
    except Exception as exc:  # noqa: BLE001 - the deletion goes on without a copy
        log.error("evidence: no copy kept before a %s was deleted (%s)", kind, type(exc).__name__)
    return kept


def held_back(db: Session, user_id: str) -> set[str]:
    """Ids of the copies about this member that they are not told about yet: serious reason, not expired."""
    return set(db.scalars(select(Evidence.id).join(Report, Report.id == Evidence.report_id).where(
        Evidence.user_id == user_id, Evidence.expires_at > utcnow(), Report.reason.in_(settings.evidence_reasons()))))


def keep_for_report(db: Session, report_id: str, actor_id: str, reason: str) -> Evidence:
    """A moderator marks a report as serious whatever reason the reporter picked."""
    from . import service

    rep = db.get(Report, report_id)
    if rep is None:
        raise NotFound("report not found")
    if not settings.evidence_on():
        raise Conflict("keeping evidence is switched off")
    if len((reason or "").strip()) < 10:
        raise BadRequest("write a reason of at least 10 characters")
    if rep.source == "staff" or rep.status == "resolved":
        raise Conflict("evidence is kept for open reports only")
    if actor_id in (rep.reporter_id, rep.target_user_id):
        raise Forbidden("another moderator must do this for a report you filed or that is about you")
    service.serialize(db, f"moderation.resolve:{report_id}")
    if for_report(db, report_id) is not None:
        raise Conflict("a copy was already kept for this report")
    try:
        item = read_item(db, rep.target_kind, rep.target_id)
    except Unreachable:
        raise Conflict("the reported content could not be read; try again in a minute") from None
    service.audit(db, actor_id, "evidence.requested", "report", rep.id, {"reason": reason[:500]})
    return store(db, rep, "moderator", actor_id, item)


# ---- staff access
def view(row: Evidence) -> dict[str, Any]:
    return {"id": row.id, "report_id": row.report_id, "kind": row.target_kind, "target_id": row.target_id,
            "user_id": row.user_id, "trigger": row.trigger, "item_state": row.item_state, "created_at": row.created_at,
            "expires_at": row.expires_at, "extended": row.extended}


def listing(db: Session, limit: int = 100, offset: int = 0) -> list[dict[str, Any]]:
    rows = db.scalars(select(Evidence).where(Evidence.expires_at > utcnow()).order_by(Evidence.created_at.desc())
                      .limit(max(1, min(limit, 200))).offset(max(0, offset)))
    return [view(r) for r in rows]


def _held(db: Session, evidence_id: str, actor_id: str) -> Evidence:
    row = db.get(Evidence, evidence_id)
    if row is None or _aware(row.expires_at) <= utcnow():
        raise NotFound("evidence not found")
    if row.user_id == actor_id:
        raise Forbidden("you cannot open evidence about yourself")
    return row


def _unseal(row: Evidence) -> dict[str, Any]:
    try:
        return json.loads(open_secret(row.sealed) or "{}")
    except Exception as exc:  # noqa: BLE001 - the key changed or the record is damaged
        log.error("evidence record cannot be decrypted (%s)", type(exc).__name__)
        raise Conflict("this record cannot be decrypted with the server's current key") from None


def subject_of(db: Session, evidence_id: str, actor_id: str) -> str | None:
    return _held(db, evidence_id, actor_id).user_id


def read(db: Session, evidence_id: str, actor_id: str, reason: str) -> dict[str, Any]:
    """The record, without the picture itself: a held picture is never shown, only its type, size and fingerprint."""
    from . import service

    row = _held(db, evidence_id, actor_id)
    service.audit(db, actor_id, "evidence.read", "evidence", row.id, {"reason": reason[:500], "report_id": row.report_id})
    db.flush()
    record = _unseal(row)
    if "image" in record:
        record["image"] = {k: v for k, v in record["image"].items() if k != "data"}
    return {**view(row), "record": record}


def held_image(db: Session, evidence_id: str, actor_id: str, reason: str) -> bytes:
    """The bytes of a held picture, for handing over to the police from the server. No route calls this."""
    from . import service

    if len((reason or "").strip()) < 10:
        raise BadRequest("write a reason of at least 10 characters")
    row = _held(db, evidence_id, actor_id)
    service.audit(db, actor_id, "evidence.image_read", "evidence", row.id, {"reason": reason[:500]})
    db.flush()
    image = _unseal(row).get("image")
    if not image:
        raise NotFound("no picture was kept")
    return base64.b64decode(image["data"])


def extend(db: Session, evidence_id: str, actor_id: str, days: int, reason: str) -> Evidence:
    """A later end, counted from today. Never an earlier one, and never past a year after it was kept."""
    from . import service

    if len((reason or "").strip()) < 10:
        raise BadRequest("write a reason of at least 10 characters")
    row = _held(db, evidence_id, actor_id)
    until = utcnow() + timedelta(days=days)
    if until <= _aware(row.expires_at):
        raise BadRequest("that is not later than the current end")
    if until > _aware(row.created_at) + timedelta(days=settings.EVIDENCE_MAX_DAYS):
        raise BadRequest("evidence can be kept for at most a year")
    row.expires_at, row.extended = until, True
    service.audit(db, actor_id, "evidence.extended", "evidence", row.id, {"reason": reason[:500], "until": _iso(until)})
    db.flush()
    return row


def purge(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Job (hourly): delete every record whose time is up. Runs also while keeping evidence is switched off."""
    from . import service

    rows = db.scalars(select(Evidence).where(Evidence.expires_at <= (now or utcnow()))).all()
    for row in rows:
        service.audit(db, "system", "evidence.deleted", "evidence", row.id, {"report_id": row.report_id})
        db.delete(row)
    db.flush()
    return {"deleted": len(rows)}

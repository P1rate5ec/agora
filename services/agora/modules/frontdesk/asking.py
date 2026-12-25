"""A reader's side: limits, storing the question, and what the reader may see of it. The AI is in answering.py."""
from __future__ import annotations

import hashlib
import hmac
import secrets
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import embeddings
from agora.core.db import nearest
from agora.core.errors import BadRequest, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.ratelimit import hashed_key, ip_bucket

from . import service as svc
from .models import Desk, DeskNote, DeskQuestion
from .provenance import clean_marks

LIMITS = {  # (max, window seconds)
    "user": (20, 3600), "ip": (8, 3600), "desk_anon": (40, 3600), "desk_all": (200, 3600),
    "desk_ai": (150, 86400),  # model calls readers of one desk can cause in a day (the owner's budget pays)
}


def ip_key(host: str) -> str:
    """A visitor's address as a rate-limit key: the shared keyed hash (agora.core.ratelimit) of the day and the
    address, IPv6 by /64. The key changes every day, so one visitor's days cannot be linked, and an unkeyed table of all
    addresses is useless. It lives only in the rate-limit rows (purged after a day), never on the question."""
    return hashed_key(f"frontdesk-ip:{utcnow().date().isoformat()}:{ip_bucket(host)}")


def _allow(db: Session, key: str, action: str, which: str) -> bool:
    return svc.allow(db, key, action, *LIMITS[which])


def enforce_limits(db: Session, desk: Desk, user_id: str | None, ip: str) -> None:
    # The caller's own budget first, so one caller over it does not use up the desk's.
    if user_id is None:
        ok = _allow(db, f"ip:{ip_key(ip)}", "frontdesk.ask.ip", "ip") and \
            _allow(db, f"desk:{desk.id}", "frontdesk.ask.desk_anon", "desk_anon")
    else:
        ok = _allow(db, user_id, "frontdesk.ask.user", "user")
    if not (ok and _allow(db, f"desk:{desk.id}", "frontdesk.ask.desk", "desk_all")):
        raise svc.too_many("too many questions; please try again later")


def _may_ask(db: Session, desk: Desk, user_id: str | None) -> None:
    """The contact rule at the moment of asking. One answer for a block, the younger-member rule and "ignored by this
    desk", so the reader learns nothing about which."""
    if user_id is None:
        if not desk.allow_anonymous:
            raise Forbidden("sign in to ask this desk")
        return
    from agora.modules.moderation import api as mod
    if user_id == desk.owner_id:
        raise BadRequest("this is your own desk; use the preview to see what readers get")
    ignored = db.scalar(select(DeskQuestion.id).where(DeskQuestion.desk_id == desk.id, DeskQuestion.asker_id == user_id,
                                                      DeskQuestion.asker_blocked.is_(True)).limit(1))
    if ignored or not mod.may_reach(db, desk.owner_id, user_id):
        raise Forbidden("this desk cannot take your question")


def submit(db: Session, desk: Desk, text: str, user_id: str | None, ip: str = "",
           no_ai: bool = False) -> tuple[DeskQuestion, str, bool]:
    """Check and store the question as waiting for the author -> (question, visitor's token, may the AI try?).
    `no_ai`: the page this reader saw promised that no AI answers (it may be a minute older than the desk's settings).
    The caller commits before `answering.settle`: a slow or failing model call then holds no lock and cannot lose it."""
    text = (text or "").strip()
    if not text or len(text) > 2000:
        raise BadRequest("a question must be 1 to 2000 characters")
    _may_ask(db, desk, user_id)
    svc.check(text, "question")
    enforce_limits(db, desk, user_id, ip)
    if svc.lock_desk(db, desk.id, share=True).status != "active":  # closed or taken down a moment ago
        raise NotFound("desk not found")
    ai_ok = desk.ai_answers and svc.ai_ready() and not no_ai
    token = secrets.token_urlsafe(24) if user_id is None else ""
    q = DeskQuestion(desk_id=desk.id, asker_id=user_id, text=text, embedding=embeddings.embed_one(text), status="escalated", ai_ok=ai_ok,
                     token_hash=_token_hash(token) if token else "")
    db.add(q)
    db.flush()
    use_ai = ai_ok and _allow(db, f"desk:{desk.id}", "frontdesk.ai", "desk_ai")
    return q, token, use_ai


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def similar_published(db: Session, desk: Desk, q: DeskQuestion) -> list[dict[str, Any]]:
    """Published answers close to this question: they may already help while it waits. Counts the repeat."""
    from .answering import min_similarity
    hits = nearest(db, DeskQuestion, DeskQuestion.embedding, q.embedding or [], k=3,
                   where=[DeskQuestion.desk_id == desk.id, DeskQuestion.id != q.id, DeskQuestion.published.is_(True),
                          DeskQuestion.status.in_(("answered", "resolved"))])
    floor = max(min_similarity(), 0.35)
    near = [(p, s) for p, s in hits if s >= floor]
    if near and near[0][1] >= 0.8:
        near[0][0].ask_count += 1
        db.flush()
    return [svc.published_view(p) for p, _ in near]


def _reader_citations(db: Session, q: DeskQuestion) -> list[dict[str, Any]]:
    """What the answer was based on, read again from notes that are quotable NOW: one made private or deleted since
    is no longer named or quoted."""
    if q.answered_by not in ("desk", "approved"):
        return []  # an answer a person wrote or edited stands on its own
    ids = [c.get("note_id") for c in q.citations or [] if c.get("note_id")]
    notes = {n.id: n for n in db.scalars(select(DeskNote).where(DeskNote.id.in_(ids), DeskNote.quotable.is_(True)))} if ids else {}
    out = []
    for c in q.citations or []:
        if c.get("ref") == "A":
            out.append({"ref": "A", "title": "Paper abstract", "excerpt": ""})
        elif (n := notes.get(c.get("note_id"))) is not None:
            out.append({"ref": c["ref"], "title": n.title, "excerpt": n.body[:300]})
    return out


def asker_view(db: Session, desk: Desk, q: DeskQuestion, token: str = "", owner_name: str | None = None) -> dict[str, Any]:
    """All a reader may know about their question. Never the draft, the reason it waits, or anything about private notes."""
    answered = q.status in ("answered", "resolved")
    msg = ""
    if q.status == "escalated":
        msg = "Your question is with the author. "
        msg += (desk.away_message or "They are away right now; it will wait for them.") if desk.away else "Their answer will show here."
    elif not answered:
        msg = "The author is not answering this question."
    cites = _reader_citations(db, q) if answered else []
    answer = q.answer if q.answered_by == "author" else clean_marks(q.answer, {c["ref"] for c in cites})
    out = {
        "question_id": q.id, "question": q.text, "status": q.status, "answered": answered,
        "answer": answer if answered else "", "answered_by": q.answered_by if answered else "",
        "label": svc.LABELS.get(q.answered_by, svc.AUTHOR_LABEL) if answered else "",
        "desk_owner": {"display_name": owner_name if owner_name is not None else svc.name_of(db, desk.owner_id)},
        "citations": cites, "message": msg,
        "asked_at": q.created_at.isoformat() if q.created_at else None,
    }
    if token:
        out["asker_token"] = token
    return out


def lookup(db: Session, desk: Desk, qid: str, user_id: str | None, token: str) -> DeskQuestion:
    """A reader's own question: the signed-in asker, or whoever holds the visitor's token."""
    q = db.get(DeskQuestion, qid)
    mine = q is not None and q.desk_id == desk.id and q.status != "hidden" and (
        bool(user_id and q.asker_id == user_id)
        or bool(token and q.token_hash and hmac.compare_digest(q.token_hash, _token_hash(token))))
    if q is None or not mine or (q.asker_id and not _reachable(db, desk, q.asker_id)):
        raise NotFound("question not found")
    return q


def _reachable(db: Session, desk: Desk, asker_id: str) -> bool:
    from agora.modules.moderation import api as mod
    return mod.may_reach(db, desk.owner_id, asker_id)


def my_questions(db: Session, user_id: str, limit: int, offset: int) -> dict[str, Any]:
    """A signed-in reader's questions on every open desk, newest first."""
    from agora.modules.moderation import api as mod
    mine = (DeskQuestion.asker_id == user_id, DeskQuestion.status != "hidden", Desk.status == "active")
    joined = Desk.id == DeskQuestion.desk_id
    owners = set(db.scalars(select(Desk.owner_id).join(DeskQuestion, joined).where(*mine).distinct()))
    seen = mod.reachable_ids(db, owners) - mod.blocked_ids(db, user_id)  # before the page is cut, so none comes out short
    rows = db.execute(select(DeskQuestion, Desk).join(Desk, joined).where(*mine, Desk.owner_id.in_(seen))
        .order_by(DeskQuestion.created_at.desc(), DeskQuestion.id).limit(limit + 1).offset(offset)).all()
    more, rows = len(rows) > limit, rows[:limit]
    names = svc.names_of(db, {d.owner_id for _, d in rows})
    return {"items": [asker_view(db, d, q, owner_name=names.get(d.owner_id, "")) | {"slug": d.slug, "title": d.title}
                      for q, d in rows], "more": more}


def withdraw(db: Session, desk: Desk, q: DeskQuestion) -> None:
    """The reader takes back a question nobody has answered."""
    if q.status != "escalated":
        raise BadRequest("only a question that is still waiting can be taken back")
    db.delete(q)
    db.flush()

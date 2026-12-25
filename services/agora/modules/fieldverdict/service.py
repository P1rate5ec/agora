"""Field Verdict: who may take part, conflicts of interest, and the questions. Match-ups and votes: voting.py. Answers
from the models: collecting.py. The ranking: boards.py."""
from __future__ import annotations

import logging
import re
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.models import User

from .models import Answer, ConflictDeclaration, FVModel, Matchup, Question
from .runners import set_runner_override  # noqa: F401 - re-export (tests, local development)
from .secrets_store import dec, enc
from .settings import cfg

log = logging.getLogger("agora.fieldverdict")
DECOY = "__decoy__"
MAX_LIVE_QUESTIONS = 30  # per member and field
MAX_QUESTIONS_PER_DAY = 10
CONFLICT_TAIL_DAYS = 90  # a withdrawn conflict still binds this long


def norm_field(f: str) -> str:
    return " ".join(f.replace("/", " ").strip().lower().split())[:80]


def vendor_key(name: str) -> str:
    """"Beta Co." and "BetaCo" are the same maker."""
    return re.sub(r"[\W_]+", "", name.casefold())


def aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


# ---- verification and conflicts ----
def verified_fields(db: Session, user_id: str) -> set[str]:
    """Fields shown by the member's own papers (integrations.works_for) or by a `field:` badge. A paper the member only
    claimed (`unverified`) does not count: anyone can claim anyone's paper."""
    out: set[str] = set()
    try:
        from agora.modules.integrations import api as integ

        for w in integ.works_for(db, user_id):
            if not w.get("unverified"):
                out |= {norm_field(t["field"]) for t in w.get("topics") or [] if t.get("field")}
        from agora.modules.profile import api as profile_api

        for b in (profile_api.persona_for(db, user_id) or {}).get("badges") or []:
            if isinstance(b, str) and b.lower().startswith("field:"):
                out.add(norm_field(b.split(":", 1)[1]))
    except Exception as exc:  # noqa: BLE001 - evidence unavailable: fewer verified fields, never more
        log.warning("field evidence unavailable (%s)", type(exc).__name__)
    return out - {""}


def require_practitioner(db: Session, user_id: str, field: str) -> None:
    if norm_field(field) not in verified_fields(db, user_id):
        raise Forbidden("only practitioners verified in this field")


def conflicts_of(db: Session, user_ids: set[str]) -> dict[str, set[str]]:
    """{member: maker keys they may not judge}, from declarations in force and the domain of their e-mail address."""
    out: dict[str, set[str]] = {u: set() for u in user_ids}
    now = utcnow()
    for c in db.scalars(select(ConflictDeclaration).where(ConflictDeclaration.user_id.in_(user_ids))):
        if c.ends_at is None or aware(c.ends_at) > now:
            out[c.user_id].add(vendor_key(c.vendor))
    domains = [(d.lower().strip().lstrip("@."), vendor_key(m.vendor)) for m in db.scalars(select(FVModel))
               for d in m.vendor_domains or [] if d.strip()]
    if domains:
        for uid, email in db.execute(select(User.id, User.email).where(User.id.in_(user_ids))):
            host = (email or "").rsplit("@", 1)[-1].lower()
            out[uid] |= {v for d, v in domains if host == d or host.endswith(f".{d}")}
    return out


def conflicted_vendors(db: Session, user_id: str) -> set[str]:
    return conflicts_of(db, {user_id})[user_id]


def conflict_list(db: Session, user_id: str) -> list[dict]:
    """What the member sees: maker names, why, and until when a withdrawn one still binds."""
    now, out, seen = utcnow(), [], set()
    for c in db.scalars(select(ConflictDeclaration).where(ConflictDeclaration.user_id == user_id)
                        .order_by(ConflictDeclaration.created_at)):
        if c.ends_at is None or aware(c.ends_at) > now:
            seen.add(vendor_key(c.vendor))
            out.append({"vendor": c.vendor, "source": "declared", "ends_at": c.ends_at.isoformat() if c.ends_at else None})
    mine = conflicted_vendors(db, user_id)
    for name in vendors(db):
        if vendor_key(name) in mine - seen:
            out.append({"vendor": name, "source": "email", "ends_at": None})
    return out


def vendors(db: Session) -> list[str]:
    found = {vendor_key(m.vendor): m.vendor for m in db.scalars(select(FVModel).where(FVModel.active.is_(True)))}
    return sorted(found.values(), key=str.casefold)


def declare_conflict(db: Session, user_id: str, vendor: str) -> None:
    """Takes effect at once: an open match-up with that maker's model is withdrawn, and earlier votes on its models no
    longer count (boards.py leaves them out)."""
    key = vendor_key(vendor)
    if not key:
        raise BadRequest("name the maker")
    mine = list(db.scalars(select(ConflictDeclaration).where(ConflictDeclaration.user_id == user_id).with_for_update()))
    same = next((c for c in mine if vendor_key(c.vendor) == key), None)
    if same is not None:
        same.ends_at = None
    elif len(mine) >= 50:
        raise Conflict("that is more makers than one person can work with")
    else:
        db.add(ConflictDeclaration(user_id=user_id, vendor=vendor.strip()[:120]))
    db.flush()
    void_conflicted(db, user_id)


def withdraw_conflict(db: Session, user_id: str, vendor: str) -> None:
    """You stopped working with that maker. It binds for another 90 days, so nobody drops a conflict just to vote."""
    for c in db.scalars(select(ConflictDeclaration).where(ConflictDeclaration.user_id == user_id)):
        if vendor_key(c.vendor) == vendor_key(vendor) and c.ends_at is None:
            c.ends_at = utcnow() + timedelta(days=CONFLICT_TAIL_DAYS)
            db.flush()
            return
    raise NotFound("you have not declared this maker")


def void_conflicted(db: Session, user_id: str) -> None:
    bad = conflicted_vendors(db, user_id)
    vendor_of = {m.id: vendor_key(m.vendor) for m in db.scalars(select(FVModel))}
    for mu in db.scalars(select(Matchup).where(Matchup.voter_id == user_id, Matchup.status == "open").with_for_update()):
        if {vendor_of.get(mu.left_model_id), vendor_of.get(mu.right_model_id)} & bad:
            mu.status, mu.closed_at = "void", utcnow()
    db.flush()


# ---- questions ----
def _check_words(*texts: str) -> None:
    from agora.modules.moderation import api as moderation

    for t in texts:
        if t and not moderation.check_text(t)[0]:
            raise BadRequest("this text breaks the community rules; please reword it")


def contribute(db: Session, user_id: str, field: str, text: str, is_gold: bool = False, decoy: str = "") -> Question:
    from agora.modules.moderation import api as moderation

    field = norm_field(field)
    require_practitioner(db, user_id, field)
    if not text.strip():
        raise BadRequest("question text required")
    if is_gold and not decoy.strip():
        raise BadRequest("a gold question needs a clearly wrong decoy answer")
    _check_words(text, decoy if is_gold else "")
    live = db.scalar(select(func.count(Question.id)).where(Question.owner_id == user_id, Question.field == field,
                                                          Question.status == "active")) or 0
    if live >= MAX_LIVE_QUESTIONS:
        raise Conflict(f"you can have {MAX_LIVE_QUESTIONS} live questions in a field; retire one first")
    if not moderation.allow_action(db, user_id, "fieldverdict.question", MAX_QUESTIONS_PER_DAY, 86400):
        raise Conflict("you have added many questions today; add more tomorrow")
    q = Question(owner_id=user_id, field=field, nonce=b"", ciphertext=b"", is_gold=is_gold,
                 retire_at=utcnow() + timedelta(days=cfg("RETIRE_DAYS", 90)))
    db.add(q)
    db.flush()
    q.nonce, q.ciphertext = enc(text.strip()[:8000], q.id)
    if is_gold:
        store_answer(db, q.id, DECOY, decoy.strip())
    db.flush()
    return q


def store_answer(db: Session, question_id: str, model_id: str, text: str) -> Answer:
    a = Answer(question_id=question_id, model_id=model_id, nonce=b"", ciphertext=b"")
    db.add(a)
    db.flush()
    a.nonce, a.ciphertext = enc(text[:8000], a.id)
    return a


def own_question(db: Session, user_id: str, qid: str) -> Question:
    q = db.scalars(select(Question).where(Question.id == qid, Question.owner_id == user_id).with_for_update()
                   .execution_options(populate_existing=True)).first()
    if q is None:
        raise NotFound("question not found")
    return q


def end_question(db: Session, q: Question, status: str = "retired") -> None:
    """Out of the comparison: the models' answers are erased and open match-ups withdrawn. Votes already given count."""
    q.status = status
    if status == "retired":
        db.execute(delete(Answer).where(Answer.question_id == q.id))
    db.execute(update(Matchup).where(Matchup.question_id == q.id, Matchup.status == "open")
               .values(status="void", closed_at=utcnow()))
    db.flush()


def erase_question(db: Session, q: Question) -> None:
    """The owner deletes it: the text goes too. The row stays without an owner, because votes point at it."""
    end_question(db, q)
    q.nonce, q.ciphertext, q.owner_id = b"", b"", "deleted"
    db.flush()


def retire_due(db: Session, now: datetime | None = None) -> int:
    due = list(db.scalars(select(Question).where(Question.status != "retired", Question.retire_at <= (now or utcnow()))
                          .limit(1000).with_for_update(skip_locked=True)))
    for q in due:
        end_question(db, q)
    return len(due)


def my_questions(db: Session, user_id: str) -> list[dict]:
    rows = list(db.scalars(select(Question).where(Question.owner_id == user_id)
                           .order_by(Question.created_at.desc(), Question.id).limit(200)))
    votes = dict(db.execute(select(Matchup.question_id, func.count(Matchup.id))
                            .where(Matchup.question_id.in_([q.id for q in rows]), Matchup.status == "voted")
                            .group_by(Matchup.question_id)).all())
    return [{**question_dict(q), "text": dec(q.nonce, q.ciphertext, q.id), "votes": votes.get(q.id, 0)} for q in rows]


def question_dict(q: Question) -> dict:
    return {"id": q.id, "field": q.field, "status": q.status, "is_gold": q.is_gold,
            "retire_at": aware(q.retire_at).isoformat(), "created_at": aware(q.created_at).isoformat()}

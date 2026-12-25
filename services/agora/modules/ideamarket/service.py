"""Idea Market, the originator's and the scorer's side: seal -> teaser -> prior art + expert scores. The builder's
side (interest, agreement, signatures, reveal, Deal Card) is in matches.py.

Invariant: `full_text` leaves this module only through `read_full_text`, which admits the owner and a builder
whose match is `signed` (both humans signed the Idea Agreement). Every builder read is logged."""
from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from agora.core import crypto, events
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.notify import notify

from . import leak, priorart, terms
from .models import Idea, IdeaMatch, IdeaReveal, IdeaScore

log = logging.getLogger("agora.ideamarket")
MAX_ACTIVE_IDEAS = 100
HIDDEN = ("private", "withdrawn")  # nobody but the owner (and a builder who signed) knows of it
SCAN = 1000  # newest ideas looked at for one browse request


def _moderation() -> Any:
    """The moderation api. It is a core module: if it cannot be loaded, block and content checks cannot run, so
    the request is refused (503) rather than let through unchecked."""
    try:
        from agora.modules.moderation import api
        return api
    except ImportError as exc:
        from fastapi import HTTPException

        log.error("moderation module unavailable: refusing the Idea Market request")
        raise HTTPException(status_code=503, detail="the safety check is unavailable; try again later") from exc


def _running(name: str) -> bool:
    from agora.core import release

    return release.is_running(name)


def _escrow() -> Any | None:
    try:
        from agora.modules.escrow import api
    except ImportError:
        return None
    return api if _running("escrow") else None


def _referee() -> Any | None:
    try:
        from agora.modules.referee import api
    except ImportError:
        return None
    return api if _running("referee") else None


def _blocked(db: Session, a: str, b: str) -> bool:
    mod = _moderation()
    try:
        return bool(mod.is_blocked(db, a, b))
    except Exception:  # noqa: BLE001 - moderation failure must not open a path: treat as blocked
        log.error("moderation.is_blocked failed")
        return True


def sealed_value(full_text: str, salt: str) -> str:
    """What is sealed and shown: only somebody with the text AND its secret code can recompute it, so a guess of the
    text cannot be tested. The same formula as a blinded seal (seal/README.md)."""
    content = hashlib.sha256(full_text.encode()).digest()
    return hmac.new(bytes.fromhex(salt), b"agora-seal/v2|commit|" + content, hashlib.sha256).hexdigest()


def local_seal_id() -> str:
    return f"local:{secrets.token_hex(16)}"


def _seal(db: Session, owner_id: str, value: str, salt: str) -> str:
    try:
        from agora.modules.seal import api as seal
    except ImportError:
        return local_seal_id()
    args = (db, owner_id, value, "ideamarket.idea", {"module": "ideamarket"})
    try:
        return str(seal.seal_hash(*args, commit_alg=seal.COMMIT_SALTED, salt=salt)["seal_id"])
    except seal.KeyUnavailable:  # no seal key on this server: the code stays here only (`detail` gives it to the owner)
        return str(seal.seal_hash(*args, commit_alg=seal.COMMIT_SALTED)["seal_id"])


def public_fingerprint(idea: Idea) -> str:
    """The sealed value if it may be shown and signed; "" for an old idea that was sealed without a secret code."""
    return idea.sha256 if idea.salt_enc else ""


def _read_warning(acknowledged: bool) -> None:
    """Nothing of an idea becomes public before its owner says they read the note about patents."""
    if not acknowledged:
        raise Conflict(terms.PUBLIC_WARNING)


def limit(db: Session, user_id: str, action: str, per_day: int) -> None:
    if not _moderation().allow_action(db, user_id, f"ideamarket.{action}", per_day, 86_400):
        from fastapi import HTTPException

        raise HTTPException(status_code=429, detail="you have done this many times today; try again tomorrow")


def check_words(text: str, what: str) -> None:
    ok, reasons = _moderation().check_text(text)
    if not ok:
        raise BadRequest(f"{what} rejected by the content filter: " + ", ".join(reasons))


# --- ideas -------------------------------------------------------------------------------------------
def _clean_fields(fields: list[str]) -> list[str]:
    return sorted({f.strip()[:100] for f in fields if f.strip()})[:12]


def _guard_public(full_text: str, parts: list[str], confirmed: bool) -> None:
    """The teaser leak check. The owner can still decide that the passage may be public."""
    if not confirmed and any(leak.copied(part, full_text) for part in parts if part):
        raise Conflict("the public part repeats words of your sealed idea. Reword it, or confirm that this passage "
                       "may be public")


def create_idea(db: Session, owner_id: str, title: str, teaser: str, full_text: str, fields: list[str],
                raw_terms: dict | None, confirm_public_overlap: bool = False, publish: bool = False,
                acknowledged: bool = False) -> Idea:
    """Sealed and private: nobody else knows it exists until `publish` (here or later)."""
    if publish:
        _read_warning(acknowledged)
    clean_terms, clean_fields = terms.normalize(raw_terms), _clean_fields(fields)
    check_words("\n".join([title, teaser, clean_terms["note"], *clean_fields]), "teaser")
    _guard_public(full_text, [title, teaser, clean_terms["note"], " ".join(clean_fields)], confirm_public_overlap)
    active = db.scalar(select(func.count()).select_from(Idea).where(Idea.owner_id == owner_id, Idea.status != "withdrawn"))
    if int(active or 0) >= MAX_ACTIVE_IDEAS:
        raise Conflict(f"you can have at most {MAX_ACTIVE_IDEAS} ideas at a time")
    salt = secrets.token_hex(32)
    value = sealed_value(full_text, salt)
    idea = Idea(owner_id=owner_id, title=title.strip(), teaser=teaser.strip(),
                full_text_enc=crypto.seal_secret(full_text), fields=clean_fields, terms=clean_terms, sha256=value,
                salt_enc=crypto.seal_secret(salt), seal_id=_seal(db, owner_id, value, salt),
                status="sealed" if publish else "private")
    db.add(idea)
    db.flush()
    events.publish(db, "ideamarket.idea_sealed", {"idea_id": idea.id, "owner_id": owner_id, "seal_id": idea.seal_id})
    return idea


def get_idea(db: Session, idea_id: str, viewer_id: str) -> Idea:
    """The owner always; a builder who signed also after a withdrawal; everyone else while it is open to them."""
    idea = db.get(Idea, idea_id)
    if idea is None:
        raise NotFound("idea not found")
    if idea.owner_id != viewer_id:
        if _blocked(db, idea.owner_id, viewer_id):
            raise NotFound("idea not found")
        gone = idea.status in HIDDEN or not _moderation().is_reachable(db, idea.owner_id)
        if gone and signed_match(db, idea.id, viewer_id) is None:
            raise NotFound("idea not found")
    return idea


def own_idea(db: Session, idea_id: str, owner_id: str, lock: bool = False) -> Idea:
    q = select(Idea).where(Idea.id == idea_id, Idea.owner_id == owner_id)
    idea = db.scalars(q.with_for_update().execution_options(populate_existing=True) if lock else q).first()
    if idea is None:
        raise NotFound("idea not found")
    return idea


def _fields_of(db: Session, user_id: str) -> set[str] | None:
    try:
        from agora.modules.matching import api as matching
        return {f.lower() for f in matching.fields_of(db, user_id)}
    except ImportError:
        return None


def list_ideas(db: Session, viewer_id: str, field: str | None = None, mine: bool = False, q: str = "",
               for_me: bool = False, sort: str = "new", cursor: int = 0,
               limit: int = 100) -> tuple[list[Idea], int | None]:
    """`for_me`: ideas in one of the viewer's own fields (what they can build or score)."""
    stmt = select(Idea).order_by(Idea.created_at.desc(), Idea.id)
    stmt = stmt.where(Idea.owner_id == viewer_id) if mine else stmt.where(Idea.status.not_in(HIDDEN))
    for word in q.lower().split()[:8]:
        stmt = stmt.where(or_(func.lower(Idea.title).contains(word, autoescape=True),
                              func.lower(Idea.teaser).contains(word, autoescape=True)))
    rows = list(db.scalars(stmt.limit(SCAN)))
    wanted = {field.strip().lower()} if field and field.strip() else None
    if for_me:
        wanted = (_fields_of(db, viewer_id) or set()) & (wanted or _fields_of(db, viewer_id) or set())
        rows = [r for r in rows if r.owner_id != viewer_id]
    if wanted is not None:
        rows = [r for r in rows if wanted & {f.lower() for f in r.fields or []}]
    if not mine:
        mod = _moderation()
        hidden = mod.blocked_ids(db, viewer_id)
        up = mod.reachable_ids(db, {r.owner_id for r in rows})
        rows = [r for r in rows if r.owner_id not in hidden and r.owner_id in up]
    if sort == "score":
        marks = aggregates(db, rows)
        rows.sort(key=lambda r: marks[r.id]["overall"] or 0, reverse=True)  # stable: newest first among equals
    return rows[cursor:cursor + limit], cursor + limit if len(rows) > cursor + limit else None


def edit_idea(db: Session, idea_id: str, owner_id: str, title: str | None = None, teaser: str | None = None,
              fields: list[str] | None = None, raw_terms: dict | None = None,
              confirm_public_overlap: bool = False, acknowledged: bool = False) -> Idea:
    """The public part and the terms offered to NEW builders. The sealed text cannot change (post a new idea), and
    matches already open keep the terms and the agreement text they have."""
    idea = own_idea(db, idea_id, owner_id, lock=True)
    if idea.status == "withdrawn":
        raise Conflict("open the idea again before you change it")
    new = (idea.title if title is None else title.strip(), idea.teaser if teaser is None else teaser.strip(),
           idea.fields if fields is None else _clean_fields(fields))
    new_terms = idea.terms if raw_terms is None else terms.normalize(raw_terms)
    if len(new[0]) < 3 or len(new[1]) < 10:
        raise BadRequest("the title needs at least 3 characters and the teaser at least 10")
    public = [new[0], new[1], str(new_terms.get("note") or ""), " ".join(new[2])]
    check_words("\n".join(public), "teaser")
    _guard_public(crypto.open_secret(idea.full_text_enc) or "", public, confirm_public_overlap)
    changed = new != (idea.title, idea.teaser, idea.fields)
    if idea.status != "private" and (changed or new_terms.get("note") != (idea.terms or {}).get("note")):
        _read_warning(acknowledged)
    idea.title, idea.teaser, idea.fields, idea.terms = new[0], new[1], new[2], new_terms
    if changed:  # scores and the prior-art hint were about the old wording
        idea.version, idea.prior_art = (idea.version or 1) + 1, None
        for uid in db.scalars(select(IdeaScore.expert_id).where(IdeaScore.idea_id == idea.id,
                                                                IdeaScore.version == idea.version - 1)):
            notify(db, uid, "ideamarket.rescore", "An idea you scored has changed; you can score it again", "",
                   {"idea_id": idea.id})
    db.flush()
    return idea


def withdraw(db: Session, idea_id: str, owner_id: str) -> Idea:
    """Hidden from everyone but the owner and builders who already signed; open matches end."""
    from . import matches

    idea = own_idea(db, idea_id, owner_id, lock=True)
    if idea.status != "withdrawn":
        idea.status = "withdrawn"
        matches.close_open(db, idea, "The idea you were matched on was withdrawn")
    db.flush()
    return idea


def reopen(db: Session, idea_id: str, owner_id: str, acknowledged: bool = False) -> Idea:
    """Public: for the first time, after a withdrawal, or to look for another builder after a match."""
    idea = own_idea(db, idea_id, owner_id, lock=True)
    if idea.status in HIDDEN:
        _read_warning(acknowledged)
    idea.status = "sealed"
    db.flush()
    return idea


def publish(db: Session, idea_id: str, owner_id: str, acknowledged: bool) -> Idea:
    if own_idea(db, idea_id, owner_id).status not in HIDDEN:
        raise Conflict("the idea is already public")
    return reopen(db, idea_id, owner_id, acknowledged)


def signed_match(db: Session, idea_id: str, builder_id: str) -> IdeaMatch | None:
    return db.execute(select(IdeaMatch).where(IdeaMatch.idea_id == idea_id, IdeaMatch.builder_id == builder_id,
                                              IdeaMatch.status == "signed")).scalars().first()


def read_full_text(db: Session, idea: Idea, viewer_id: str) -> str | None:
    """The ONLY way the full text leaves the module. None when the viewer may not read it."""
    if not idea.full_text_enc:  # erased with its owner's account
        return None
    if idea.owner_id == viewer_id:
        return crypto.open_secret(idea.full_text_enc)
    m = signed_match(db, idea.id, viewer_id)
    if m is None or m.owner_signed_at is None or m.builder_signed_at is None or _blocked(db, idea.owner_id, viewer_id):
        return None
    db.add(IdeaReveal(idea_id=idea.id, match_id=m.id, viewer_id=viewer_id))
    db.flush()
    events.publish(db, "ideamarket.idea_revealed", {"idea_id": idea.id, "match_id": m.id, "viewer_id": viewer_id})
    return crypto.open_secret(idea.full_text_enc)


# --- prior art and expert scores -------------------------------------------------------------------
def run_prior_art(db: Session, idea_id: str, owner_id: str) -> Idea:
    idea = own_idea(db, idea_id, owner_id)
    client = priorart.get_client()
    if client is not None and idea.status in HIDDEN:  # an outside service would be told about it
        raise Conflict("this check sends the title and teaser to an outside service, so publish the idea first")
    if client is None:  # default: other members' public teasers on Agora, compared locally
        hidden = _moderation().blocked_ids(db, owner_id)
        others = db.scalars(select(Idea).where(Idea.owner_id != owner_id, Idea.status.not_in(HIDDEN))
                            .order_by(Idea.created_at.desc()).limit(500))
        client = priorart.LocalPriorArtClient([{"title": o.title, "text": f"{o.title}. {o.teaser}",
                                                "source": f"agora:idea:{o.id}"} for o in others
                                               if o.owner_id not in hidden])
    # Only the public title + teaser are sent to the client; the sealed full text never leaves the module.
    result = priorart.assess(client.similar(f"{idea.title}. {idea.teaser}", limit=5))
    idea.prior_art = {**result, "basis": "title+teaser", "checked_at": utcnow().isoformat()}
    db.flush()
    return idea


def _expert_ok(db: Session, idea: Idea, expert_id: str) -> bool:
    mine = _fields_of(db, expert_id)
    if mine is None:
        return True  # matching not installed: any other human may score (logged assumption)
    return bool(mine & {f.lower() for f in idea.fields or []})


def score_block(db: Session, idea: Idea, user_id: str) -> str | None:
    """Why this member may not score this idea, in words for them; None when they may."""
    if idea.owner_id == user_id:
        return "you cannot score your own idea"
    if not _expert_ok(db, idea, user_id):
        return "only people working in one of the idea's fields can score it"
    if db.scalar(select(IdeaMatch.id).where(IdeaMatch.idea_id == idea.id, IdeaMatch.builder_id == user_id,
                                            IdeaMatch.status.in_(("proposed", "accepted", "signed")))):
        return "you are a builder on this idea, so you cannot also score it"
    return None


def my_score(db: Session, idea_id: str, user_id: str) -> IdeaScore | None:
    return db.scalars(select(IdeaScore).where(IdeaScore.idea_id == idea_id, IdeaScore.expert_id == user_id)).first()


def add_score(db: Session, idea_id: str, expert_id: str, novelty: int, specificity: int, feasibility: int,
              note: str = "") -> Idea:
    idea = get_idea(db, idea_id, expert_id)
    why = score_block(db, idea, expert_id)
    if why:
        raise Forbidden(why)
    if note.strip():
        check_words(note, "note")
    _moderation().allow_action(db, expert_id, "ideamarket.score", 10_000, 60)  # serialises a double tap
    row = my_score(db, idea.id, expert_id)
    if row is None or row.version != (idea.version or 1):
        notify(db, idea.owner_id, "ideamarket.scored", "An expert scored your idea", "", {"idea_id": idea.id})
    if row is None:
        row = IdeaScore(idea_id=idea.id, expert_id=expert_id)
        db.add(row)
    row.novelty, row.specificity, row.feasibility, row.note = novelty, specificity, feasibility, note.strip()[:1000]
    row.version = idea.version or 1
    db.flush()
    return idea


def remove_score(db: Session, idea_id: str, expert_id: str) -> None:
    row = my_score(db, idea_id, expert_id)
    if row is None:
        raise NotFound("you have not scored this idea")
    db.delete(row)
    db.flush()


def scores_given(db: Session, user_id: str) -> list[tuple[IdeaScore, Idea]]:
    rows = db.execute(select(IdeaScore, Idea).join(Idea, Idea.id == IdeaScore.idea_id)
                      .where(IdeaScore.expert_id == user_id, Idea.status.not_in(HIDDEN))
                      .order_by(IdeaScore.updated_at.desc()).limit(200)).all()
    hidden = _moderation().blocked_ids(db, user_id)
    return [(s, i) for s, i in rows if i.owner_id not in hidden]


def scores_received(db: Session, idea_id: str, owner_id: str) -> list[IdeaScore]:
    idea = own_idea(db, idea_id, owner_id)
    return list(db.scalars(select(IdeaScore).where(IdeaScore.idea_id == idea.id).order_by(IdeaScore.id)))


def aggregates(db: Session, ideas: list[Idea]) -> dict[str, dict[str, Any]]:
    """Averages per idea, from the scores of its current version only."""
    version = {i.id: i.version or 1 for i in ideas}
    rows: dict[str, list[IdeaScore]] = {i: [] for i in version}
    for s in db.scalars(select(IdeaScore).where(IdeaScore.idea_id.in_(list(version)))):
        if (s.version or 1) == version[s.idea_id]:
            rows[s.idea_id].append(s)
    out: dict[str, dict[str, Any]] = {}
    for iid, scores in rows.items():
        a: dict[str, Any] = {"count": len(scores), "novelty": None, "specificity": None, "feasibility": None,
                             "overall": None}
        if scores:
            for k in ("novelty", "specificity", "feasibility"):
                a[k] = round(sum(getattr(r, k) for r in scores) / len(scores), 2)
            a["overall"] = round((a["novelty"] + a["specificity"] + a["feasibility"]) / 3, 2)
        out[iid] = a
    return out


def aggregate(db: Session, idea_id: str) -> dict:
    idea = db.get(Idea, idea_id)
    return aggregates(db, [idea])[idea_id] if idea is not None else {"count": 0, "novelty": None, "specificity": None,
                                                                     "feasibility": None, "overall": None}

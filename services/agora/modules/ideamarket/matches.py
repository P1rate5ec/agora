"""Idea Market, from interest to Deal Card: a builder offers (or is invited), the originator accepts, both agree on the
terms and sign the same text, only then is the idea revealed; then the optional overlap check and the payment.

A signature is for one exact text: the signer sends the hash of the agreement they read, and any change of terms voids
both signatures. Notifications and events carry ids only."""
from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from agora.core import crypto, events
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.notify import notify

from . import leak, service, terms
from .models import Idea, IdeaMatch

log = logging.getLogger("agora.ideamarket")
OVERLAP_QUESTION = "Does the second party's material already describe the same core idea as the first party's?"
OPEN = ("invited", "proposed", "accepted")
LIVE = (*OPEN, "signed")
OPEN_DAYS = 30


# --- helpers -----------------------------------------------------------------------------------------
def tell(db: Session, m: IdeaMatch, user_id: str, kind: str, title: str) -> None:
    notify(db, user_id, f"ideamarket.{kind}", title, "", {"match_id": m.id, "idea_id": m.idea_id})


def other(m: IdeaMatch, user_id: str) -> str:
    return m.builder_id if user_id == m.owner_id else m.owner_id


def get_match(db: Session, match_id: str, user_id: str) -> IdeaMatch:
    m = db.get(IdeaMatch, match_id)
    if m is None or user_id not in (m.owner_id, m.builder_id):
        raise NotFound("match not found")
    return m


def lock(db: Session, match_id: str, user_id: str) -> IdeaMatch:
    """Locked until the transaction ends: two signatures at the same moment must see each other."""
    get_match(db, match_id, user_id)
    db.flush()
    return db.execute(select(IdeaMatch).where(IdeaMatch.id == match_id).with_for_update()
                      .execution_options(populate_existing=True)).scalar_one()


def _not_blocked(db: Session, m: IdeaMatch) -> None:
    if service._blocked(db, m.owner_id, m.builder_id):
        raise NotFound("match not found")


def _write_agreement(m: IdeaMatch, idea: Idea) -> None:
    m.agreement = terms.agreement_text(idea.title, service.public_fingerprint(idea), idea.seal_id, m.terms)
    m.agreement_sha256 = terms.agreement_hash(m.agreement)
    m.owner_signed_at = m.builder_signed_at = None


def _renew(m: IdeaMatch) -> None:
    m.expires_at = utcnow() + timedelta(days=OPEN_DAYS)


def my_matches(db: Session, user_id: str, idea_id: str = "") -> list[IdeaMatch]:
    q = select(IdeaMatch).where(or_(IdeaMatch.owner_id == user_id, IdeaMatch.builder_id == user_id))
    if idea_id:
        q = q.where(IdeaMatch.idea_id == idea_id)
    return list(db.scalars(q.order_by(IdeaMatch.created_at.desc()).limit(200)))


# --- finding a builder -------------------------------------------------------------------------------
def suggest_builders(db: Session, idea_id: str, owner_id: str, limit: int = 10) -> list[dict]:
    """People whose public profile fits the public part of the idea. Only the title, teaser and fields are used."""
    idea = service.own_idea(db, idea_id, owner_id)
    try:
        from agora.modules.account import api as account
        from agora.modules.matching import api as matching
    except ImportError:
        return []
    taken = set(db.scalars(select(IdeaMatch.builder_id).where(IdeaMatch.idea_id == idea.id)))
    text = " ".join([idea.title, idea.teaser, *(idea.fields or [])])
    found = matching.search_people(db, text, exclude_user_ids={owner_id, *taken}, limit=limit * 2, viewer_id=owner_id)
    mod = service._moderation()
    return [{"user_id": f["user_id"], "why": f.get("why", "")} for f in found
            if account.is_adult(db, f["user_id"]) and mod.may_reach(db, owner_id, f["user_id"])][:limit]


def invite(db: Session, idea_id: str, owner_id: str, builder_id: str) -> IdeaMatch:
    """Ask someone to look at the teaser. They see the terms; nothing of the sealed text. One invitation per person."""
    idea = service.own_idea(db, idea_id, owner_id, lock=True)
    if idea.status == "private":
        raise Conflict("publish the idea first: an invitation shows its public part")
    if idea.status != "sealed":
        raise Conflict(f"idea is {idea.status}")
    from agora.modules.account import api as account

    if builder_id == owner_id or not service._moderation().may_reach(db, owner_id, builder_id) \
            or not account.is_adult(db, builder_id):
        raise NotFound("this person cannot be invited")
    if db.scalar(select(IdeaMatch.id).where(IdeaMatch.idea_id == idea.id, IdeaMatch.builder_id == builder_id)):
        raise Conflict("you already have a match with this person, or already asked them")
    service.limit(db, owner_id, "invite", 20)
    m = IdeaMatch(idea_id=idea.id, owner_id=owner_id, builder_id=builder_id, pitch="", status="invited",
                  terms=dict(idea.terms), terms_by=owner_id, idea_version=idea.version or 1)
    _write_agreement(m, idea)
    _renew(m)
    db.add(m)
    db.flush()
    tell(db, m, builder_id, "invited", "You are invited to look at an idea in your field")
    return m


def express_interest(db: Session, idea_id: str, builder_id: str, pitch: str) -> IdeaMatch:
    service.get_idea(db, idea_id, builder_id)  # 404 when blocked either way
    idea = db.execute(select(Idea).where(Idea.id == idea_id).with_for_update()
                      .execution_options(populate_existing=True)).scalar_one()
    if idea.owner_id == builder_id:
        raise BadRequest("you cannot match with your own idea")
    if idea.status != "sealed":
        raise Conflict(f"idea is {idea.status}")
    service.check_words(pitch, "pitch")
    mine = list(db.scalars(select(IdeaMatch).where(IdeaMatch.idea_id == idea.id, IdeaMatch.builder_id == builder_id)))
    if any(m.status in ("proposed", "accepted", "signed") for m in mine):
        raise Conflict("you already have a match on this idea")
    invited = next((m for m in mine if m.status == "invited"), None)
    if invited is not None:  # the originator already said yes to this person: straight to the agreement
        m = invited
        m.pitch, m.status = pitch[:4000], "accepted"
    else:
        if any(m.status == "declined" and m.idea_version == (idea.version or 1) for m in mine):
            raise Conflict("the originator has already answered you on this idea")
        service.limit(db, builder_id, "interest", 20)
        m = IdeaMatch(idea_id=idea.id, owner_id=idea.owner_id, builder_id=builder_id, pitch=pitch[:4000],
                      terms=dict(idea.terms), terms_by=idea.owner_id, idea_version=idea.version or 1)
        _write_agreement(m, idea)
        db.add(m)
    _renew(m)
    db.flush()
    events.publish(db, "ideamarket.interest", {"match_id": m.id, "idea_id": idea.id, "builder_id": builder_id})
    tell(db, m, idea.owner_id, "interest", "A builder is interested in your idea")
    return m


# --- answers -----------------------------------------------------------------------------------------
def accept(db: Session, match_id: str, owner_id: str) -> IdeaMatch:
    m = lock(db, match_id, owner_id)
    if m.owner_id != owner_id:
        raise Forbidden("only the idea's originator can do this")
    if m.status == "accepted":
        return m
    if m.status != "proposed":
        raise Conflict(f"match is {m.status}")
    _not_blocked(db, m)
    m.status = "accepted"
    _renew(m)
    db.flush()
    tell(db, m, m.builder_id, "accepted", "Your interest was accepted: read and sign the agreement")
    return m


def stop(db: Session, match_id: str, user_id: str, by: str | None = None) -> IdeaMatch:
    """Either side ends an unsigned match: `declined` (originator) or `withdrawn` (builder)."""
    m = lock(db, match_id, user_id)
    owner = user_id == m.owner_id
    if by and by != ("owner" if owner else "builder"):
        raise Forbidden("only the idea's originator can do this" if by == "owner" else "only the builder can do this")
    if m.status not in OPEN:
        raise Conflict(f"match is {m.status}")
    was = m.status
    m.status, m.expires_at = "declined" if owner else "withdrawn", None
    m.owner_signed_at = m.builder_signed_at = None
    db.flush()
    if owner:
        tell(db, m, m.builder_id, "declined",
             "An invitation was taken back" if was == "invited" else "Your interest was declined")
    else:
        tell(db, m, m.owner_id, "withdrawn", "A builder is no longer interested in your idea")
    return m


def propose_terms(db: Session, match_id: str, user_id: str, raw: dict[str, Any]) -> IdeaMatch:
    """Either side changes the terms before both have signed. Every change voids the signatures given so far."""
    m = lock(db, match_id, user_id)
    if m.status not in ("proposed", "accepted"):
        raise Conflict("the terms are fixed once both have signed" if m.status == "signed" else f"match is {m.status}")
    _not_blocked(db, m)
    new = terms.normalize(raw)
    if new == terms.normalize({k: v for k, v in (m.terms or {}).items() if k in terms.KNOWN_KEYS}, stored=True):
        return m
    idea = db.get(Idea, m.idea_id)
    if idea is None:
        raise NotFound("match not found")
    if new["note"]:
        service.check_words(new["note"], "note")
        if user_id == m.owner_id and leak.copied(new["note"], crypto.open_secret(idea.full_text_enc) or ""):
            raise Conflict("the note repeats words of your sealed idea, and the builder can read it before signing")
    service.limit(db, user_id, "terms", 50)
    m.terms, m.terms_by = new, user_id
    _write_agreement(m, idea)
    _renew(m)
    db.flush()
    tell(db, m, other(m, user_id), "terms", "The terms were changed: read them again before you sign")
    return m


def sign(db: Session, match_id: str, user_id: str, agreement_sha256: str) -> IdeaMatch:
    """Caller must be a human (route). Both signatures -> signed -> reveal allowed."""
    # the idea first, like every other step that touches both, so a withdrawal at the same moment cannot deadlock
    db.execute(select(Idea.id).where(Idea.id == get_match(db, match_id, user_id).idea_id).with_for_update())
    m = lock(db, match_id, user_id)
    if m.status == "signed":
        return m
    if m.status != "accepted":
        raise Conflict("the originator must accept the match before the Idea Agreement can be signed")
    _not_blocked(db, m)
    if not agreement_sha256:
        raise BadRequest("read the agreement first: agreement_sha256 of the text you are signing is required")
    if agreement_sha256 != m.agreement_sha256:
        raise Conflict("the agreement has changed since you opened it; read it again before you sign")
    if user_id == m.owner_id:
        m.owner_signed_at = m.owner_signed_at or utcnow()
    else:
        m.builder_signed_at = m.builder_signed_at or utcnow()
    if m.owner_signed_at and m.builder_signed_at:
        m.status, m.expires_at = "signed", None
        idea = db.get(Idea, m.idea_id)
        if idea is not None and idea.status == "sealed":
            idea.status = "matched"
        events.publish(db, "ideamarket.agreement_signed",
                       {"match_id": m.id, "idea_id": m.idea_id, "owner_id": m.owner_id, "builder_id": m.builder_id,
                        "agreement_sha256": m.agreement_sha256})
        for uid in (m.owner_id, m.builder_id):
            tell(db, m, uid, "signed", "Idea Agreement signed by both sides")
    else:
        tell(db, m, other(m, user_id), "your_turn", "The other side has signed the Idea Agreement: it is your turn")
    db.flush()
    return m


# --- after both have signed --------------------------------------------------------------------------
def _overlap(db: Session, idea: Idea, m: IdeaMatch, existing_work: str) -> None:
    """Forgetful Referee: does the builder's existing work already contain the idea? Answers only are kept."""
    ref = service._referee()
    if ref is None or not existing_work.strip():
        m.overlap_check = "skipped"
        return
    try:
        with db.begin_nested():
            res = ref.run_check(db, {"kind": "user", "id": idea.owner_id}, {"kind": "user", "id": m.builder_id},
                                [OVERLAP_QUESTION], crypto.open_secret(idea.full_text_enc) or "", existing_work,
                                requested_by=m.builder_id, origin="ideamarket", origin_ref=m.id)
        m.overlap = {"answers": res.get("answers", {}), "session_id": res.get("session_id"),
                     "attested": res.get("attested")}
        m.overlap_check = "done"
    except Exception as exc:  # noqa: BLE001 - optional check; it can be tried again
        log.warning("ideamarket overlap check failed for match %s: %s", m.id, type(exc).__name__)
        m.overlap_check = "failed"


def run_overlap(db: Session, match_id: str, builder_id: str, existing_work: str) -> IdeaMatch:
    """Referee overlap check. Only after BOTH humans signed, so a builder cannot probe a sealed idea by guessing."""
    m = lock(db, match_id, builder_id)
    if m.builder_id != builder_id:
        raise Forbidden("only the builder can submit existing work for the overlap check")
    if m.status != "signed":
        raise Conflict("the overlap check runs only after both sides have signed the Idea Agreement")
    if m.overlap_check == "done":
        raise Conflict("the overlap check has already run for this match")
    _not_blocked(db, m)
    idea = db.get(Idea, m.idea_id)
    if idea is None or not idea.full_text_enc:
        raise NotFound("match not found")
    _overlap(db, idea, m, existing_work)
    if m.overlap_check == "done":
        tell(db, m, m.owner_id, "overlap", "The builder ran the overlap check: see the answer")
    db.flush()
    return m


def deal_state(db: Session, m: IdeaMatch) -> str | None:
    """The Deal Card's state, or None when there is none (or escrow is off)."""
    escrow = service._escrow() if m.deal_id else None
    status = getattr(escrow, "deal_status", None)
    if status is None:
        return None
    try:
        return str(status(db, m.deal_id)["state"])
    except NotFound:
        return None


def create_deal(db: Session, match_id: str, user_id: str, amount_minor: int | None = None,
                currency: str | None = None) -> IdeaMatch:
    """Open the Deal Card for the one-off payment both signed (builder pays, originator is paid). No money moves here.
    The amount comes from the signed terms; a caller that names one must name the same."""
    m = lock(db, match_id, user_id)
    if m.status != "signed":
        raise Conflict("both sides must sign the Idea Agreement before a Deal Card is created")
    if m.deal_id and deal_state(db, m) != "cancelled":  # after a cancelled Deal Card a new one can be opened
        return m
    _not_blocked(db, m)
    t = m.terms or {}
    amount, cur = t.get("amount_minor"), t.get("currency") or "USD"
    if not amount:
        raise Conflict("the signed agreement has no one-off payment")
    if (amount_minor is not None and amount_minor != amount) or (currency and currency.upper() != cur):
        raise Conflict(f"the agreement you both signed says {terms.money(amount, cur)}")
    escrow = service._escrow()
    if escrow is None:
        return m  # deal_id stays null; the app says that payments are not available yet
    idea = db.get(Idea, m.idea_id)
    deal = escrow.create_deal(
        db, m.builder_id, m.owner_id, f"Idea Market: {idea.title if idea is not None else 'idea'}"[:200],
        [{"amount_minor": amount, "description": "Payment to the idea's originator under the Idea Agreement",
          "condition": "both_sign_off"}],
        buyer_id=m.builder_id, description=f"Idea Agreement {m.agreement_sha256}", currency=cur,
        card={"deliverable": "Full idea text as sealed (already revealed under the signed Idea Agreement)",
              "licence": {"terms": m.agreement or ""}})
    propose = getattr(escrow, "propose", None)
    if propose is not None:  # fixes the card: nobody can edit terms that both have already signed
        propose(db, str(deal["id"]), m.builder_id)
    m.deal_id = str(deal["id"])
    db.flush()
    events.publish(db, "ideamarket.deal_created", {"match_id": m.id, "deal_id": m.deal_id})
    tell(db, m, other(m, user_id), "deal", "The Deal Card for your agreement is ready")
    return m


# --- endings -----------------------------------------------------------------------------------------
def close_open(db: Session, idea: Idea, title: str) -> None:
    """End every unsigned match of an idea (withdrawn, or its owner left)."""
    for m in db.scalars(select(IdeaMatch).where(IdeaMatch.idea_id == idea.id, IdeaMatch.status.in_(OPEN)).with_for_update()):
        m.status, m.expires_at, m.owner_signed_at, m.builder_signed_at = "expired", None, None, None
        tell(db, m, m.builder_id, "closed", title)


def expire(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Job: unsigned matches nobody moved for OPEN_DAYS."""
    now = now or utcnow()
    now = now if now.tzinfo else now.replace(tzinfo=UTC)
    rows = list(db.scalars(select(IdeaMatch).where(
        IdeaMatch.status.in_(OPEN), or_(IdeaMatch.expires_at <= now, IdeaMatch.expires_at.is_(None)))
        .limit(500).with_for_update(skip_locked=True)))
    n = 0
    for m in rows:
        if m.expires_at is None:  # from before time limits existed
            m.expires_at = now + timedelta(days=OPEN_DAYS)
            continue
        m.status, m.expires_at, m.owner_signed_at, m.builder_signed_at = "expired", None, None, None
        n += 1
        for uid in (m.owner_id, m.builder_id):
            tell(db, m, uid, "expired", "A match on an idea ran out of time before both had signed")
    db.flush()
    return {"expired": n}

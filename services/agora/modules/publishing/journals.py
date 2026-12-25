"""Overlay journals: the journal itself, its policies and its editorial board. Papers in it: submissions.py.

Ships behind AGORA_FLAG_JOURNALS (off by default): a journal without a real editorial board, COPE-style policies
and integrity checks would be a predatory journal (spec Risks). Nothing here makes Agora a recognised publisher."""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.models import User
from agora.core.notify import notify

from .common import clean, lock, names
from .models import PubBoardMember, PubJournal, PubSubmission

ROLES = ("editor_in_chief", "handling_editor", "board_member")
ROLE_NAMES = {"editor_in_chief": "editor in chief", "handling_editor": "handling editor", "board_member": "board member"}
EDITORS = ("editor_in_chief", "handling_editor")
POLICY_KEYS = ("peer_review", "ai_use", "conflict_of_interest", "corrections", "ethics")
PLACEHOLDER = "TODO: write COPE-aligned policy (a human editorial board must approve it)"
DEFAULT_POLICIES = dict.fromkeys(POLICY_KEYS, PLACEHOLDER)
NO_ISSN = "0000-0000"
_ISSN = re.compile(r"^(\d{4})-?(\d{3}[\dXx])$")


def normalise_issn(text: str) -> str:
    """NNNN-NNNC with a correct check character, or 400. Only the form is checked, not who the ISSN belongs to."""
    m = _ISSN.match(text.strip())
    digits = (m.group(1) + m.group(2)).upper() if m else ""
    if not digits or digits == "00000000":
        raise BadRequest("an ISSN has eight characters, such as 2049-3630")
    total = sum(int(d) * w for d, w in zip(digits[:7], range(8, 1, -1), strict=True))
    if (total + (10 if digits[7] == "X" else int(digits[7]))) % 11:
        raise BadRequest("this ISSN has a typing mistake: its last character does not fit the others")
    return f"{digits[:4]}-{digits[4:]}"


def _policies(given: dict[str, str]) -> dict[str, str]:
    unknown = set(given) - set(POLICY_KEYS)
    if unknown:
        raise BadRequest(f"unknown policy; the policies are {', '.join(POLICY_KEYS)}")
    return {k: clean(v, 20_000, "policy") or PLACEHOLDER for k, v in given.items()}


def create_journal(db: Session, admin_id: str, name: str, field: str, policies: dict[str, str] | None = None,
                   description: str = "") -> PubJournal:
    j = PubJournal(name=clean(name, 200, "name", required=True), field=clean(field, 100, "field", required=True),
                   description=clean(description, 5000, "description"), created_by=admin_id,
                   policies={**DEFAULT_POLICIES, **_policies(policies or {})})
    db.add(j)
    db.flush()
    return j


def get_journal(db: Session, journal_id: str) -> PubJournal:
    j = db.get(PubJournal, journal_id)
    if j is None:
        raise NotFound("journal not found")
    return j


def board(db: Session, journal_id: str) -> list[PubBoardMember]:
    """People who agreed to serve."""
    return list(db.scalars(select(PubBoardMember).where(PubBoardMember.journal_id == journal_id,
                                                        PubBoardMember.accepted_at.is_not(None))
                           .order_by(PubBoardMember.created_at)))


def role_of(db: Session, journal_id: str, user_id: str) -> PubBoardMember | None:
    m = _row(db, journal_id, user_id)
    return m if m is not None and m.accepted_at is not None else None


def _row(db: Session, journal_id: str, user_id: str) -> PubBoardMember | None:
    return db.scalar(select(PubBoardMember).where(PubBoardMember.journal_id == journal_id, PubBoardMember.user_id == user_id))


def require_board(db: Session, journal_id: str, user_id: str) -> PubBoardMember:
    m = role_of(db, journal_id, user_id)
    if m is None:
        raise Forbidden("editorial board only")
    return m


def require_visible(db: Session, journal: PubJournal, user_id: str, is_admin: bool) -> None:
    """A journal that never opened is only for its board, people invited to it and admins."""
    if journal.status == "setup" and not is_admin and _row(db, journal.id, user_id) is None:
        raise NotFound("journal not found")


def add_board_member(db: Session, journal: PubJournal, user_id: str, role: str) -> PubBoardMember:
    """Invite someone (or change a member's role). Nobody is on a board before they accept."""
    if role not in ROLES:
        raise BadRequest(f"role must be one of {', '.join(ROLES)}")
    journal = lock(db, PubJournal, journal.id, "journal")
    u = db.get(User, user_id)
    if u is None or u.is_agent or u.status != "active":
        raise BadRequest("board members must be human users")
    m = _row(db, journal.id, user_id)
    if m is not None and m.role == role:
        raise Conflict("already on the board")
    if m is None:
        m = PubBoardMember(journal_id=journal.id, user_id=user_id, role=role)
        db.add(m)
        notify(db, user_id, "publishing.board_invitation", "Invitation to an editorial board",
               f"You were asked to be {ROLE_NAMES[role]} of \"{journal.name}\". It only starts if you accept.",
               {"journal_id": journal.id})
    else:
        m.role = role
        notify(db, user_id, "publishing.board_role", "Your role on an editorial board changed",
               f"You are now {ROLE_NAMES[role]} of \"{journal.name}\".", {"journal_id": journal.id})
    db.flush()
    _pause_if_incomplete(db, journal)
    return m


def answer_board_invitation(db: Session, journal: PubJournal, user_id: str, accept: bool) -> None:
    m = _row(db, journal.id, user_id)
    if m is None or m.accepted_at is not None:
        raise NotFound("no open invitation")
    if accept:
        m.accepted_at = utcnow()
    else:
        db.delete(m)
    db.flush()


def remove_board_member(db: Session, journal: PubJournal, user_id: str) -> None:
    """By an admin, or by the member themselves. A journal whose board becomes too small is paused, not closed."""
    journal = lock(db, PubJournal, journal.id, "journal")
    m = _row(db, journal.id, user_id)
    if m is None:
        raise NotFound("not on the board")
    db.delete(m)
    db.flush()
    _pause_if_incomplete(db, journal)


def _pause_if_incomplete(db: Session, journal: PubJournal) -> None:
    if journal.status == "active" and activation_problems(db, journal):
        journal.status = "paused"
        for m in board(db, journal.id):
            notify(db, m.user_id, "publishing.journal_paused", "A journal is paused",
                   f"\"{journal.name}\" takes no decisions until its board is complete again.", {"journal_id": journal.id})
        db.flush()


def activation_problems(db: Session, journal: PubJournal) -> list[str]:
    probs = []
    bm = board(db, journal.id)
    if not any(m.role == "editor_in_chief" for m in bm):
        probs.append("needs an editor in chief")
    if len(bm) < 3:
        probs.append("needs at least 3 board members (real, respected researchers: human check)")
    if any(journal.policies.get(k, PLACEHOLDER).startswith("TODO") for k in POLICY_KEYS):
        probs.append("COPE-style policies still placeholders")
    if journal.issn == NO_ISSN:
        probs.append("ISSN is a placeholder")
    return probs


def update_journal(db: Session, journal: PubJournal, name: str | None = None, field: str | None = None,
                   description: str | None = None, policies: dict[str, str] | None = None) -> PubJournal:
    """By an admin or the editor in chief (the route checks). Articles keep the journal's name on their DOI record,
    so name and field are fixed once something was published."""
    journal = lock(db, PubJournal, journal.id, "journal")
    if name is not None or field is not None:
        if db.scalar(select(PubSubmission.id).where(PubSubmission.journal_id == journal.id,
                                                    PubSubmission.status == "published").limit(1)):
            raise Conflict("this journal has published articles, so its name and field stay as they are")
        journal.name = clean(name, 200, "name", required=True) if name is not None else journal.name
        journal.field = clean(field, 100, "field", required=True) if field is not None else journal.field
    if description is not None:
        journal.description = clean(description, 5000, "description")
    if policies:
        journal.policies = {**journal.policies, **_policies(policies)}
        _pause_if_incomplete(db, journal)
    db.flush()
    return journal


def activate(db: Session, journal: PubJournal, issn: str | None = None) -> PubJournal:
    journal = lock(db, PubJournal, journal.id, "journal")
    if issn:
        issn = normalise_issn(issn)
        if db.scalar(select(PubJournal.id).where(PubJournal.issn == issn, PubJournal.id != journal.id).limit(1)):
            raise Conflict("another journal here already has this ISSN")
        journal.issn = issn
    probs = activation_problems(db, journal)
    if probs:
        raise Conflict("journal cannot be activated: " + "; ".join(probs))
    journal.status = "active"
    db.flush()
    return journal


def require_active(journal: PubJournal) -> None:
    if journal.status != "active":
        raise Conflict("this journal is not open: its board, policies or ISSN are not complete")


def list_for(db: Session, user_id: str, is_admin: bool = False) -> list[dict[str, Any]]:
    """Open and paused journals for everyone, plus those still being set up for their board and admins."""
    roles = {m.journal_id: m for m in db.scalars(select(PubBoardMember).where(PubBoardMember.user_id == user_id))}
    q = select(PubJournal).order_by(PubJournal.name).limit(200)
    if not is_admin:
        q = q.where((PubJournal.status != "setup") | PubJournal.id.in_(list(roles)))
    rows = list(db.scalars(q))
    counts = {j: n for j, n in db.execute(select(PubSubmission.journal_id, func.count()).where(
        PubSubmission.status == "published").group_by(PubSubmission.journal_id))}
    return [{"id": j.id, "name": j.name, "field": j.field, "description": j.description, "status": j.status,
             "issn": None if j.issn == NO_ISSN else j.issn, "articles": counts.get(j.id, 0),
             "my_role": roles[j.id].role if j.id in roles else None,
             "my_invitation_open": j.id in roles and roles[j.id].accepted_at is None} for j in rows]


def journal_view(db: Session, j: PubJournal, viewer_id: str = "", staff: bool = False) -> dict[str, Any]:
    rows = list(db.scalars(select(PubBoardMember).where(PubBoardMember.journal_id == j.id).order_by(PubBoardMember.created_at)))
    called = names(db, {m.user_id for m in rows})
    me = next((m for m in rows if m.user_id == viewer_id), None)
    inside = staff or (me is not None and me.accepted_at is not None)

    def person(m: PubBoardMember) -> dict[str, Any]:
        return {"user_id": m.user_id, "display_name": called.get(m.user_id, ""), "role": m.role,
                "accepted": m.accepted_at is not None}

    return {"id": j.id, "name": j.name, "field": j.field, "description": j.description, "issn": j.issn,
            "issn_is_placeholder": j.issn == NO_ISSN, "policies": j.policies, "status": j.status,
            "activation_problems": activation_problems(db, j),
            "board": [person(m) for m in rows if m.accepted_at is not None],
            # who was asked and has not answered is not public
            "invited": [person(m) for m in rows if m.accepted_at is None] if inside else [],
            "my_role": me.role if me and me.accepted_at else None,
            "my_invitation": me.role if me and me.accepted_at is None else None,
            "statement": "Agora is not a recognised publisher; this journal is not indexed or accredited."}

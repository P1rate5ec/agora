"""The labs' side: invitations, signing the terms, ethics confirmation, sealed submission, dropping out."""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core import events, groups
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.models import Group

from . import schema as sch
from .common import (
    OPEN,
    active,
    check_texts,
    invite_of,
    labs_of,
    may_reach,
    past_deadline,
    submission_of,
    tell,
)
from .models import MHInvite, MHLab, MHStudy, MHSubmission
from .service import add_problem, seal, sha

MAX_INVITES = 200
MAX_DEVIATION = 1_000
ETHICS = ("pending", "approved", "not_required")


def recruit(db: Session, s: MHStudy, query: str | None, limit: int) -> list[dict]:
    from agora.modules.matching import api as matching
    from agora.modules.moderation import api as moderation

    if s.status != "recruiting" or past_deadline(s):
        raise Conflict("study is not recruiting")
    labs = labs_of(db, s.id)
    if len(active(labs)) >= s.target_labs:
        raise Conflict("all lab places are taken")
    invited = set(db.scalars(select(MHInvite.user_id).where(MHInvite.study_id == s.id)))
    room = MAX_INVITES - len(invited)
    if room <= 0:
        raise Conflict(f"this study has already sent {MAX_INVITES} invitations")
    if not moderation.allow_action(db, s.proposer_id, "manyhands.recruit", 20, 86400):
        raise HTTPException(429, "that is enough searches for today; try again tomorrow")
    text = query or " ".join([s.title, *s.required_methods, *map(str, s.materials)])
    skip = [s.proposer_id, *invited, *(lab.rep_user_id for lab in labs)]
    try:
        found = matching.search_people(db, text, exclude_user_ids=skip, limit=min(limit, room), viewer_id=s.proposer_id,
                                       basis="public")  # typed text: it must not test who has a hidden field (N4)
    except Exception as exc:  # the proposer must know the search failed, not read it as "nobody fits"
        raise HTTPException(503, "could not search for labs just now; try again in a moment") from exc
    out = []
    for hit in found[:room]:
        uid = hit["user_id"]
        if uid in invited or uid == s.proposer_id or not may_reach(db, s.proposer_id, uid):
            continue
        invited.add(uid)
        inv = MHInvite(study_id=s.id, user_id=uid, score=float(hit.get("score", 0)), why=str(hit.get("why", ""))[:500])
        db.add(inv)
        tell(db, uid, "invite", "You are invited to run a multi-lab study", s)
        out.append({"user_id": uid, "score": inv.score, "why": inv.why})
    db.flush()
    return out


def decline(db: Session, study_id: str, user_id: str) -> None:
    inv = invite_of(db, study_id, user_id)
    if inv is None or inv.status != "invited":
        raise NotFound("no invitation")
    inv.status = "declined"


def _ethics(s: MHStudy, status: str, reference: str) -> tuple[str, str]:
    reference = reference.strip()[:200]
    if status not in ETHICS:
        raise BadRequest(f"ethics status must be one of {ETHICS}")
    if s.ethics_required and status == "not_required":
        raise BadRequest("this study needs an ethics approval or a written exemption from every lab")
    if s.ethics_required and status == "approved" and not reference:
        raise BadRequest("give the reference number of your ethics approval or exemption")
    check_texts(reference)
    return status, reference


def join(db: Session, s: MHStudy, user_id: str, group_id: str, terms_hash: str, signed_name: str,
         ethics: tuple[str, str] = ("pending", "")) -> MHLab:
    """`s` must be locked. Signing again reactivates a lab that dropped out (while sign-ups are open), or hands a lab
    whose signer left the group to another member (any time before release)."""
    if s.status not in OPEN:
        raise Conflict("study is not recruiting")
    labs = labs_of(db, s.id)
    lab = next((x for x in labs if x.group_id == group_id), None)
    # A signed lab whose signer left may always name a new one; anything else needs open sign-ups.
    takeover = lab is not None and lab.status == "accepted" and not groups.is_member(db, group_id, lab.rep_user_id)
    if not takeover and s.status != "recruiting":
        raise Conflict("study is not recruiting")
    if not takeover and past_deadline(s):
        raise Conflict("the deadline has passed")
    if user_id == s.proposer_id:
        raise BadRequest("the proposer is already an author")
    if not may_reach(db, s.proposer_id, user_id):
        raise NotFound("study not found")
    groups.require_member(db, group_id, user_id)
    g = db.get(Group, group_id)
    if g is None or g.kind == "discuss":
        raise BadRequest("sign up with a lab or working group, not a post discussion")
    if groups.is_member(db, group_id, s.proposer_id):
        raise Conflict("the proposer is in this group, so it cannot take part as a separate lab")
    if terms_hash != s.terms_hash:
        raise BadRequest("the terms you signed are not the sealed ones; read the current terms first")
    name = " ".join(signed_name.split())[:200]
    if len(name) < 2:
        raise BadRequest("sign with your name")
    check_texts(name)
    if any(x.rep_user_id == user_id and x.group_id != group_id for x in active(labs)):
        raise Conflict("you already sign for another lab in this study")
    if lab is not None and lab.status != "dropped":
        if not takeover:
            raise Conflict("this lab already signed")
    elif len(active(labs)) >= s.target_labs:
        raise Conflict("all lab places are taken")
    status, ref = _ethics(s, *ethics)
    if lab is None:
        lab = MHLab(study_id=s.id, group_id=group_id)
        db.add(lab)
    lab.rep_user_id, lab.lab_name, lab.status, lab.dropped_reason = user_id, g.name[:200], "accepted", ""
    lab.signed_terms_hash, lab.signed_name, lab.signed_at = terms_hash, name, utcnow()
    lab.ethics_status, lab.ethics_ref, lab.reminded_at = status, ref, None
    inv = invite_of(db, s.id, user_id)
    if inv:
        inv.status = "joined"
    try:
        db.flush()
    except IntegrityError as exc:  # two members of one group signing at once
        raise Conflict("this lab already signed") from exc
    tell(db, s.proposer_id, "lab_joined", "A lab signed the terms", s)
    events.publish(db, "manyhands.lab_joined", {"study_id": s.id, "lab_id": lab.id, "group_id": group_id})
    return lab


def _rep(db: Session, lab: MHLab, user_id: str) -> None:
    if lab.rep_user_id != user_id or not groups.is_member(db, lab.group_id, user_id):
        raise Forbidden("only the person who signed for the lab, while still a member, can do this")


def set_ethics(db: Session, s: MHStudy, lab: MHLab, user_id: str, status: str, reference: str) -> MHLab:
    _rep(db, lab, user_id)
    if s.status not in OPEN or lab.status != "accepted":
        raise Conflict("the ethics confirmation can no longer change")
    lab.ethics_status, lab.ethics_ref = _ethics(s, status, reference)
    db.flush()
    return lab


def dropout(db: Session, s: MHStudy, lab: MHLab, user_id: str, reason: str) -> MHLab:
    m = groups.membership(db, lab.group_id, user_id)
    if m is None or (lab.rep_user_id != user_id and m.role != "admin"):
        raise Forbidden("only the lab's signer or an admin of the lab group can withdraw it")
    if s.status not in OPEN:
        raise Conflict("this study is over")
    if lab.status == "submitted":
        raise Conflict("data already submitted")
    if lab.status == "dropped":
        raise Conflict("this lab already dropped out")
    check_texts(reason)
    lab.status, lab.dropped_reason = "dropped", reason.strip()[:500]
    db.flush()
    tell(db, s.proposer_id, "lab_dropped", "A lab dropped out", s)
    return lab


def check_rows(s: MHStudy, rows: Any) -> list[dict]:
    """Every problem with these rows, without storing anything."""
    return sch.row_errors(s.data_schema, rows)


def submit(db: Session, s: MHStudy, lab: MHLab, user_id: str, rows: Any, version: int, deviations: list[str]) -> MHSubmission:
    """`s` must be locked (so a release cannot run between the checks and the insert)."""
    _rep(db, lab, user_id)
    if s.status not in OPEN:
        raise Conflict("the study no longer accepts data")
    if lab.status == "dropped":
        raise Conflict("this lab dropped out")
    if submission_of(db, lab.id) is not None:
        raise Conflict("this lab already submitted (sealed submissions cannot be replaced)")
    if s.ethics_required and lab.ethics_status != "approved":
        raise Conflict("confirm your lab's ethics approval before returning data")
    if version != s.protocol_version:
        raise BadRequest(f"protocol version must be {s.protocol_version}")
    deviations = [d.strip() for d in deviations if d.strip()]
    if any(len(d) > MAX_DEVIATION for d in deviations):
        raise BadRequest(f"keep each deviation under {MAX_DEVIATION} characters")
    errs = check_rows(s, rows)
    if errs:
        raise HTTPException(400, {"message": "invalid data: " + "; ".join(map(sch.error_line, errs[:5])), "errors": errs})
    texts = [v for row in rows for v in row.values() if isinstance(v, str)]
    check_texts("\n".join([*deviations, *texts]))
    digest = sha({"rows": rows, "deviations": deviations, "version": version})
    sub = MHSubmission(study_id=s.id, lab_id=lab.id, rows=rows, protocol_version=version, deviations=deviations,
                       sha256=digest, late=past_deadline(s))
    sub.seal_id = seal(db, user_id, digest, "manyhands_submission", {"study_id": s.id, "lab_id": lab.id})
    if sub.seal_id is None:
        add_problem(s, f"seal:{lab.id}")
    db.add(sub)
    lab.status = "submitted"
    try:
        db.flush()
    except IntegrityError as exc:
        raise Conflict("this lab already submitted (sealed submissions cannot be replaced)") from exc
    tell(db, s.proposer_id, "submitted", "A lab submitted sealed data", s)
    events.publish(db, "manyhands.submitted", {"study_id": s.id, "lab_id": lab.id, "late": sub.late})
    return sub


def signer_left(db: Session, group_id: str, user_id: str) -> None:
    """The person who signed for a lab left the group before returning data: someone has to sign again."""
    q = (select(MHLab, MHStudy).join(MHStudy, MHStudy.id == MHLab.study_id)
         .where(MHLab.group_id == group_id, MHLab.rep_user_id == user_id, MHLab.status == "accepted",
                MHStudy.status.in_(OPEN)))
    for _, s in db.execute(q):
        tell(db, s.proposer_id, "signer_left", "A lab's signer left their group", s)
        for uid in groups.member_ids(db, group_id, humans_only=True):
            tell(db, uid, "needs_signer", "Your lab needs a new signer for a study", s)


def places_taken(db: Session, study_ids: list[str]) -> dict[str, int]:
    q = (select(MHLab.study_id, func.count()).where(MHLab.study_id.in_(study_ids), MHLab.status != "dropped")
         .group_by(MHLab.study_id))
    return {sid: n for sid, n in db.execute(q)} if study_ids else {}

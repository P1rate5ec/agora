"""Release: when results may be unblinded, pooling, authorship exactly as signed, credit and the draft paper."""
from __future__ import annotations

import logging
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.errors import Conflict
from agora.core.ids import utcnow

from . import schema as sch
from .common import (
    GONE,
    OPEN,
    active,
    aware,
    get_study,
    labs_of,
    past_deadline,
    submissions,
    tell,
)
from .models import MHLab, MHStudy, MHSubmission
from .service import add_problem, seal
from .terms import unique_labels

log = logging.getLogger("agora.manyhands")
REMIND_BEFORE = timedelta(hours=48)
NO_DRAFT = "draft_no_group"  # nothing to retry: the proposer named no group


def readiness(db: Session, s: MHStudy, labs: list[MHLab] | None = None) -> tuple[bool, str]:
    """(may the results be released now, why or why not)."""
    if s.status == "released":
        return True, "released"
    if s.status not in OPEN:
        return False, "the study is not running"
    live = active(labs_of(db, s.id) if labs is None else labs)
    n = sum(1 for lab in live if lab.status == "submitted")
    full = s.status == "closed" or len(live) >= s.target_labs
    if live and n == len(live) and full and n >= s.min_labs:
        return True, "all labs are in"
    if past_deadline(s):
        if n >= s.min_labs:
            return True, "deadline passed"
        return False, f"the deadline passed with {n} of the {s.min_labs} labs needed"
    return False, "waiting for labs or the deadline"


def author_list(s: MHStudy, on_time: list[tuple[MHSubmission, MHLab]], labels: dict[str, str]) -> list[dict]:
    """`on_time` is in submission order."""
    labs = [lab for _, lab in on_time]
    if s.authorship_rule in ("alphabetical_by_lab", "proposer_first_then_alphabetical"):
        labs = sorted(labs, key=lambda lab: labels[lab.id].casefold())
    out = [{"user_id": lab.rep_user_id, "lab": labels[lab.id], "group_id": lab.group_id, "role": "lab"} for lab in labs]
    proposer = {"user_id": s.proposer_id, "lab": "", "group_id": s.group_id, "role": "proposer"}
    if s.authorship_rule.startswith("proposer_first"):
        return [proposer, *out]
    return [*out, proposer]


def release(db: Session, s: MHStudy) -> MHStudy:
    """Unblind once (the study row is locked, so two requests cannot both log credit or make two drafts)."""
    s = get_study(db, s.id, lock=True)
    if s.status == "released":
        return s
    labs = labs_of(db, s.id)
    ok, why = readiness(db, s, labs)
    if not ok:
        raise Conflict(f"cannot release yet: {why}")
    by_id = {lab.id: lab for lab in labs}
    subs = [x for x in submissions(db, s.id) if by_id[x.lab_id].status == "submitted"]
    labels = unique_labels([(lab.id, lab.lab_name) for lab in labs])
    for x in subs:  # judged against the deadline as it now stands (it may have moved later)
        x.late = aware(x.submitted_at) > aware(s.deadline)  # type: ignore[operator]
    pooled = sch.pool(s.data_schema, {labels[x.lab_id]: x.rows for x in subs})
    pooled["deviations"] = {labels[x.lab_id]: x.deviations for x in subs if x.deviations}
    pooled["late_labs"] = [labels[x.lab_id] for x in subs if x.late]
    pooled["authors"] = author_list(s, [(x, by_id[x.lab_id]) for x in subs if not x.late], labels)
    pooled["acknowledged"] = [{"user_id": by_id[x.lab_id].rep_user_id, "lab": labels[x.lab_id]} for x in subs if x.late]
    pooled["submission_hashes"] = [x.sha256 for x in subs]
    pooled["lab_ids"] = [x.lab_id for x in subs]
    s.pooled, s.status, s.released_at = pooled, "released", utcnow()
    db.flush()
    for x in subs:
        _credit_lab(db, s, by_id[x.lab_id], x)
    _credit_proposer(db, s)
    _draft(db, s)
    for lab in active(labs):
        tell(db, lab.rep_user_id, "released", "Pooled results are released", s)
    tell(db, s.proposer_id, "released", "Pooled results are released", s)
    events.publish(db, "manyhands.released", {"study_id": s.id})
    return s


def _log_entry(db: Session, group_id: str, s: MHStudy, user_id: str, kind: str, text: str, hashes: list[str]) -> bool:
    try:
        from agora.modules.ledger import api as ledger

        with db.begin_nested():
            ledger.log_contribution(db, group_id, s.id, user_id, kind, text, hashes=hashes)
        return True
    except Exception as exc:  # noqa: BLE001 - ledger off, or the person left the group: shown to the proposer
        log.warning("ledger credit for study %s not logged (%s)", s.id, type(exc).__name__)
        return False


def _credit_lab(db: Session, s: MHStudy, lab: MHLab, sub: MHSubmission) -> None:
    if lab.rep_user_id == GONE:
        return
    when = " (after the deadline)" if sub.late else ""
    text = f"Ran the Many Hands protocol '{s.title}' and returned sealed data{when}"
    if not _log_entry(db, lab.group_id, s, lab.rep_user_id, "data", text, [sub.sha256]):
        add_problem(s, f"credit:{lab.id}")


def _credit_proposer(db: Session, s: MHStudy) -> None:
    if not s.group_id or s.proposer_id == GONE:
        return
    hashes = [s.protocol_hash] if s.protocol_hash else []
    if not _log_entry(db, s.group_id, s, s.proposer_id, "idea", f"Designed and coordinated '{s.title}'", hashes):
        add_problem(s, "credit:proposer")


def _draft(db: Session, s: MHStudy) -> None:
    """Start a draft paper in the proposer's group. Never blocks a release; a failure is shown and can be retried."""
    if not s.group_id:
        add_problem(s, NO_DRAFT)
        return
    try:
        from agora.modules.publishing import api as publishing

        with db.begin_nested():
            res = publishing.create_manuscript_shell(
                db, s.proposer_id, s.title, group_id=s.group_id, authors=(s.pooled or {}).get("authors", []),
                source_kind="manyhands", source_id=s.id, abstract=s.summary or "")
        s.manuscript_id = (res or {}).get("id")
    except Exception as exc:  # noqa: BLE001 - publishing off, or the proposer left the group
        log.warning("manuscript draft for study %s failed (%s)", s.id, type(exc).__name__)
    if not s.manuscript_id:
        add_problem(s, "draft")


def retry(db: Session, s: MHStudy) -> MHStudy:
    """Run again only the follow-ups that failed."""
    s = get_study(db, s.id, lock=True)
    todo, s.problems = list(s.problems or []), None
    labs = {lab.id: lab for lab in labs_of(db, s.id)}
    subs = {x.lab_id: x for x in submissions(db, s.id)}
    for code in todo:
        kind, _, ref = code.partition(":")
        if kind == "protocol_seal":
            s.seal_id = seal(db, s.proposer_id, s.protocol_hash or "", "manyhands_protocol",
                             {"study_id": s.id, "version": s.protocol_version})
            if s.seal_id is None:
                add_problem(s, code)
        elif kind == "seal" and ref in subs:
            x = subs[ref]
            x.seal_id = seal(db, labs[ref].rep_user_id, x.sha256, "manyhands_submission",
                             {"study_id": s.id, "lab_id": ref})
            if x.seal_id is None:
                add_problem(s, code)
        elif kind == "credit" and ref == "proposer":
            _credit_proposer(db, s)
        elif kind == "credit" and ref in subs:
            _credit_lab(db, s, labs[ref], subs[ref])
        elif kind == "draft":
            _draft(db, s)
        else:
            add_problem(s, code)
    db.flush()
    return s


def _remind(db: Session, s: MHStudy) -> None:
    now = utcnow()
    if not past_deadline(s):
        if aware(s.deadline) - now > REMIND_BEFORE:  # type: ignore[operator]
            return
        for lab in labs_of(db, s.id):
            if lab.status == "accepted" and lab.reminded_at is None:
                lab.reminded_at = now
                tell(db, lab.rep_user_id, "due_soon", "Your lab's data is due within two days", s)
    elif s.short_notified_at is None:
        s.short_notified_at = now
        tell(db, s.proposer_id, "too_few", "Deadline passed with too few labs: move it later or cancel", s)


def run_due(db: Session) -> int:
    """Release what is due, remind labs, and tell proposers who are short of labs. One bad study never stops the rest."""
    released = 0
    for s in db.scalars(select(MHStudy).where(MHStudy.status.in_(OPEN))).all():
        try:
            with db.begin_nested():
                if readiness(db, s)[0]:
                    release(db, s)
                    released += 1
                else:
                    _remind(db, s)
        except Exception:  # logged; the next run tries again
            log.exception("release check for study %s failed", s.id)
    return released

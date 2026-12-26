"""Agora fine-tuning labs: field labs where Agora's expert staff help a group fine-tune or adapt a model.
This file: labs, their team, and the life of an engagement up to the agreed plan. See `sources.py` (data and consent),
`jobs.py` (training runs), `acceptance.py` (results, acceptance, hand-over) and `views.py` (what each side sees)."""
from __future__ import annotations

import re

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core import events, sideeffects
from agora.core.auth import Principal
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.groups import get_group, require_group_admin, require_member
from agora.core.models import User
from agora.modules.moderation import api as moderation

from . import basemodels, exams, training
from .common import (
    LOCATIONS,
    OPEN,
    STAFF_ROLE,  # noqa: F401 - re-export
    get_engagement,  # noqa: F401 - re-export
    is_group_admin,
    is_staff,
    jobs_of,
    lab_team,
    lock,
    places_taken,
    record,
    require_open,
    require_staff,
    running,
    staff_row,
    sync_status,
    tell_group,
    tell_staff,
    terms_sha256,
)
from .models import Engagement, Lab, LabStaff

MAX_OPEN_PER_GROUP = 5
CURRENCY = re.compile(r"^[A-Z]{3}$")
PURGE = "ftlabs.remove_files"


def _admin(p: Principal) -> None:
    if not p.is_admin or p.is_agent:
        raise Forbidden("Agora admins only")


def get_lab(db: Session, lab_id: str) -> Lab:
    lab = db.get(Lab, lab_id)
    if lab is None:
        raise NotFound("lab not found")
    return lab


def create_lab(db: Session, p: Principal, name: str, field: str, capacity: int, description: str = "") -> Lab:
    _admin(p)
    lab = Lab(name=name.strip(), field=field.strip().lower(), capacity=max(1, min(1000, capacity)),
              description=description, created_by=p.user_id)
    if not lab.name or not lab.field:
        raise BadRequest("A lab needs a name and a field.")
    db.add(lab)
    db.flush()
    return lab


def update_lab(db: Session, p: Principal, lab_id: str, capacity: int | None, description: str | None) -> Lab:
    _admin(p)
    lab = get_lab(db, lab_id)
    if capacity is not None:
        lab.capacity = max(1, min(1000, capacity))
    if description is not None:
        lab.description = description
    db.flush()
    return lab


def add_staff(db: Session, p: Principal, lab_id: str, user_id: str, title: str = "expert") -> LabStaff:
    _admin(p)
    get_lab(db, lab_id)
    user = db.get(User, user_id)
    if user is None or user.status != "active" or user.is_agent:
        raise NotFound("member not found")
    s = staff_row(db, lab_id, user_id)
    if s is None:
        s = LabStaff(lab_id=lab_id, user_id=user_id)
        db.add(s)
    s.title = (title.strip() or "expert")[:120]
    db.flush()
    return s


def remove_staff(db: Session, p: Principal, lab_id: str, user_id: str) -> None:
    _admin(p)
    get_lab(db, lab_id)
    s = staff_row(db, lab_id, user_id)
    if s is not None:
        db.delete(s)
        db.flush()


def request(db: Session, p: Principal, lab_id: str, group_id: str, goal: str, base_model: str = "",
            training_location: str = "group_workspace") -> Engagement:
    require_member(db, group_id, p.user_id)
    lab = get_lab(db, lab_id)
    if training_location not in LOCATIONS:
        raise BadRequest(f"training_location must be one of {', '.join(LOCATIONS)}")
    if not goal.strip():
        raise BadRequest("Say what the model should become better at.")
    open_now = db.execute(select(func.count()).select_from(Engagement).where(
        Engagement.group_id == group_id, Engagement.status.in_(OPEN))).scalar_one()
    if open_now >= MAX_OPEN_PER_GROUP:
        raise Conflict(f"This group already has {MAX_OPEN_PER_GROUP} open requests with the labs.")
    team = lab_team(db, lab_id)
    if team and team <= moderation.blocked_ids(db, p.user_id):
        raise Forbidden("This lab cannot take a request from you. Choose another lab, or let somebody else in your group ask.")
    e = Engagement(lab_id=lab_id, group_id=group_id, requested_by=p.user_id, goal=goal.strip()[:4000],
                   base_model=base_model.strip()[:200], training_location=training_location)
    db.add(e)
    db.flush()
    record(db, e, "requested", p.user_id)
    name = get_group(db, group_id).name
    tell_staff(db, e, "requested", f"New request for {lab.name}", f"{name} asks for help with a model.", skip=p.user_id)
    tell_group(db, e, "requested", f"{name} asked {lab.name} for help", "The lab reads it and proposes a plan.", skip=p.user_id)
    events.publish(db, "ftlabs.requested", {"engagement_id": e.id, "lab_id": lab_id, "group_id": group_id})
    return e


def _milestones(rows: list[dict]) -> list[dict]:
    out = []
    for m in rows[:20]:
        title = str(m.get("title") or "").strip()[:200]
        if title:
            out.append({"title": title, "due": str(m["due"])[:10] if m.get("due") else None, "done": False})
    return out


def scope(db: Session, p: Principal, e: Engagement, *, milestones: list[dict], mode: str, exam_id: str = "",
          threshold: float = 0.0, price_minor: int = 0, currency: str = "USD", base_model: str = "",
          training_location: str = "", plan_note: str = "", plan_spec: dict | None = None) -> Engagement:
    """Staff propose a plan, or a new version of it. The group must agree to every version."""
    require_staff(db, p, e)
    lab = get_lab(db, e.lab_id)
    if db.get_bind().dialect.name == "postgresql":
        db.execute(select(Lab.id).where(Lab.id == lab.id).with_for_update())  # one place is never given twice
    e = lock(db, e)
    if e.status not in ("requested", "scoped", "agreed", "trained"):
        raise Conflict("Stop the training first, then propose a new plan." if e.status == "training" else
                       "The plan can no longer be changed.")
    if places_taken(db, e.lab_id, besides=e.id) >= lab.capacity:
        raise Conflict("This lab is full. Finish another engagement or raise the number of places first.")
    location = training_location or e.training_location
    model = base_model.strip()[:200] or e.base_model
    if location not in LOCATIONS:
        raise BadRequest(f"training_location must be one of {', '.join(LOCATIONS)}")
    if location not in open_locations():
        raise BadRequest("Training on the group's own workspace is not possible yet. Propose training on Agora's computers; "
                         "the group decides when it agrees to the plan.")
    if not model:
        raise BadRequest("Choose the starting model for the plan.")
    if not training.get_backend().practice and basemodels.get(model) is None:
        raise BadRequest("That starting model is not installed on the training computer. Choose one from the list.")
    if price_minor < 0 or not CURRENCY.match(currency.upper()):
        raise BadRequest("The price must be 0 or more, in a three-letter currency.")
    if price_minor and not running("escrow"):
        raise BadRequest("Payments are not switched on, so a plan cannot have a price. Set it to 0.")
    _set_acceptance(db, e, mode, exam_id, threshold)
    if e.deal_id and (price_minor, currency.upper()) != (e.price_minor, e.currency):
        raise Conflict("There is already a payment deal for this price. End this engagement and start a new one to change it.")
    if plan_spec:
        try:
            e.plan_spec = training.validate_spec({**plan_spec, "base_model": model})
        except ValueError as exc:
            raise BadRequest(str(exc)) from exc
    else:
        e.plan_spec = {}
    e.milestones, e.plan_note = _milestones(milestones), plan_note.strip()[:4000]
    e.base_model, e.training_location = model, location
    e.price_minor, e.currency = price_minor, currency.upper()
    e.lead_id = e.lead_id if e.deal_id and e.lead_id else p.user_id  # the deal names its seller
    e.staff_ids = sorted(set(e.staff_ids) | {p.user_id})
    again = e.terms_version > 0
    e.terms_version += 1
    e.status, e.agreed_by, e.agreed_terms_sha256 = "scoped", None, None
    db.flush()
    record(db, e, "plan_changed" if again else "plan_proposed", p.user_id)
    tell_group(db, e, "plan", f"{lab.name} proposed a {'new ' if again else ''}plan",
               "Read it and agree, or talk to the lab first.", skip=p.user_id)
    return e


def _set_acceptance(db: Session, e: Engagement, mode: str, exam_id: str, threshold: float) -> None:
    if mode not in ("exam", "manual"):
        raise BadRequest("Choose how the model is accepted: exam or manual.")
    if mode == "manual":
        e.acceptance_exam_id, e.acceptance_exam_version = None, None
        e.acceptance_exam_items, e.acceptance_threshold = [], 0.0
    else:
        if not exams.available():
            raise BadRequest("House Exam is not switched on. Choose: the group checks the model itself.")
        if not 0 < threshold <= 1:
            raise BadRequest("The pass mark must be above 0 and at most 100%.")
        exam = exams.require_exam(db, e.group_id, exam_id)
        e.acceptance_exam_id, e.acceptance_exam_version = exam["id"], exam["version"]
        e.acceptance_exam_items, e.acceptance_threshold = exam["items"], threshold
    e.acceptance_mode = mode


def agree(db: Session, p: Principal, e: Engagement, terms_hash: str) -> Engagement:
    """A human group admin agrees to exactly the plan they saw (named by its fingerprint)."""
    require_group_admin(db, e.group_id, p.user_id)
    e = lock(db, e)
    if e.status != "scoped":
        raise Conflict("There is no plan waiting for an answer.")
    if terms_hash.lower() != terms_sha256(e):
        raise Conflict("The plan changed while you were reading it. Look at the new version first.")
    if e.price_minor > 0:
        if e.lead_id == p.user_id:
            raise Forbidden("You proposed this paid plan yourself. Another group admin has to agree to it.")
        if e.deal_id is None:
            e.deal_id = _create_deal(db, p, e)
    e.status, e.agreed_by, e.agreed_terms_sha256 = "agreed", p.user_id, terms_sha256(e)
    sync_status(db, e)
    db.flush()
    record(db, e, "agreed", p.user_id)
    tell_staff(db, e, "agreed", "The group agreed to your plan", "You can start once the data is registered.", skip=p.user_id)
    tell_group(db, e, "agreed", "The plan is agreed", "Next: register the data to train on.", skip=p.user_id)
    events.publish(db, "ftlabs.agreed", {"engagement_id": e.id, "group_id": e.group_id})
    return e


def _create_deal(db: Session, p: Principal, e: Engagement) -> str:
    """Draft escrow deal, buyer = group. If it cannot be made, nothing is agreed: a price is never dropped silently."""
    if not running("escrow") or not e.lead_id:
        raise Conflict("Payments are not switched on, so a plan with a price cannot be agreed. Ask the lab for a new plan.")
    from agora.modules.escrow import api as escrow_api

    # Always "both sign off": an exam result is linked to a model by people, so it must never release money by itself.
    milestone = {"amount_minor": e.price_minor, "description": "The group accepted the model",
                 "condition": "both_sign_off", "params": {}}
    try:
        with db.begin_nested():
            deal = escrow_api.create_deal(db, created_by=p.user_id, seller_id=e.lead_id, buyer_group_id=e.group_id,
                                          title="Fine-tuning lab engagement", purpose="hire", currency=e.currency,
                                          milestones=[milestone])
    except Exception as exc:
        raise Conflict("The payment deal could not be made, so nothing was agreed. Try again later or ask the lab for a "
                       "plan without a price.") from exc
    return deal["id"]


def end(db: Session, p: Principal, e: Engagement, reason: str) -> Engagement:
    """The lab declines or stops, or the group cancels. Stops training and removes the data and unaccepted models."""
    from . import jobs

    staff = is_staff(db, p, e.lab_id)
    admin = is_group_admin(db, e.group_id, p.user_id)
    e = lock(db, e)
    require_open(e)
    own_request = e.requested_by == p.user_id and e.status == "requested"
    if not (staff or admin or own_request):
        raise Forbidden("Only a group admin or the lab can end this.")
    if staff and not admin and not reason.strip():
        raise BadRequest("Tell the group why, in a sentence.")
    before = e.status in ("requested", "scoped") and not jobs_of(db, e)  # a new plan later on is not a new request
    as_group = admin or own_request
    e.status = "cancelled" if as_group else "declined" if before else "failed"
    e.end_reason = reason.strip()[:2000]
    jobs.stop_all(db, e)
    remove_files(db, e)
    record(db, e, e.status, p.user_id, e.end_reason)
    tail = " The payment deal is separate: settle or cancel it on the deal's own page." if e.deal_id else ""
    if as_group:
        tell_staff(db, e, "ended", "The group cancelled its engagement", e.end_reason + tail, skip=p.user_id)
        tell_group(db, e, "ended", "The lab engagement was cancelled", e.end_reason + tail, skip=p.user_id)
    else:
        title = "The lab could not take your request" if before else "The lab ended the engagement"
        tell_group(db, e, "ended", title, e.end_reason + tail, skip=p.user_id)
        tell_staff(db, e, "ended", "An engagement was ended", e.end_reason, skip=p.user_id)
    events.publish(db, "ftlabs.ended", {"engagement_id": e.id, "group_id": e.group_id, "status": e.status})
    return e


def set_milestone(db: Session, p: Principal, e: Engagement, index: int, done: bool) -> Engagement:
    require_staff(db, p, e)
    e = lock(db, e)
    require_open(e)
    if not 0 <= index < len(e.milestones):
        raise NotFound("milestone not found")
    e.milestones = [{**m, "done": done} if i == index else m for i, m in enumerate(e.milestones)]
    db.flush()
    return e


# ---- files on the training host ---------------------------------------------------------------------------------
def remove_files(db: Session, e: Engagement, source_id: str = "", job_ids: list[str] | None = None,
                 data_only: bool = False) -> None:
    """After the commit: delete one source's file and some models, all data files, or everything of the engagement."""
    everything = not source_id and job_ids is None and not data_only
    if everything:
        from agora.core.ids import utcnow

        e.files_removed_at = utcnow()
    sideeffects.enqueue(db, PURGE, {"engagement_id": e.id, "source_id": source_id, "job_ids": job_ids or [],
                                    "everything": everything, "data_only": data_only})


def open_locations() -> list[str]:
    """Where training can really run. A backend on Agora's computers never reads a group's workspace."""
    return list(LOCATIONS) if training.get_backend().practice else ["agora_managed"]


def options() -> dict:
    """What the forms can offer right now, so a screen never shows a choice the server will refuse."""
    from .sources import LICENCES

    backend = training.get_backend()
    models = [] if backend.practice else [m.public() for m in basemodels.installed().values()]
    return {"practice": backend.practice, "locations": open_locations(), "base_models": models, "licences": list(LICENCES),
            "methods": [m for m in training.METHODS if backend.practice or m != "qlora"],
            "gpus": sorted(training.GPU_PRESETS), "exam_available": exams.available(),
            "payments_available": running("escrow"), "ownership_available": running("ipregistry"),
            "upload_available": not backend.practice}

"""The daily Pilot Match job (expiry, refills, reminders) and the outcome counts for staff."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core.ids import utcnow
from agora.core.notify import notify
from agora.jobs import each_item

from . import service
from .matching import ANSWER_WITHIN, UNSEEN, admins_to_tell, aware, human_admins, match
from .models import PMFeedback, PMInvite, PMPilot

REMIND_BEFORE = timedelta(days=3)  # days before the end of the window
BATCH = 200


def tick(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Idempotent: every step reads the row again under a lock and only moves it forward."""
    now = now or utcnow()
    done = {"closed": 0, "expired": 0, "invited": 0, "reminded": 0}
    for pid in list(db.scalars(select(PMPilot.id).where(PMPilot.status == "open", PMPilot.window_end <= now).limit(BATCH))):
        with each_item(db, "pilot"):
            p = service.get_pilot(db, pid, lock=True)
            if p.status == "open":
                service.close_pilot(db, p)
                done["closed"] += 1
    late = select(PMInvite.pilot_id).where(PMInvite.status.in_(("invited", "withheld")), PMInvite.created_at <= now - ANSWER_WITHIN)
    for pid in list(db.scalars(late.distinct().limit(BATCH))):
        with each_item(db, "pilot"):
            p = service.get_pilot(db, pid, lock=True)
            for inv in db.scalars(select(PMInvite).where(PMInvite.pilot_id == pid, PMInvite.status.in_(("invited", "withheld")),
                                                         PMInvite.created_at <= now - ANSWER_WITHIN)
                                  .with_for_update().execution_options(populate_existing=True)):
                inv.status = "expired" if inv.status == "invited" else "lapsed"
                done["expired"] += 1
            db.flush()
            if p.status == "open":
                done["invited"] += len(match(db, p, now))
    due = select(PMInvite.id).join(PMPilot, PMPilot.id == PMInvite.pilot_id).where(
        PMInvite.status == "accepted", PMInvite.reminded_at.is_(None), PMPilot.window_end <= now + REMIND_BEFORE)
    for iid in list(db.scalars(due.limit(BATCH))):
        with each_item(db, "pilot invite"):
            inv = service._get(db, PMInvite, iid, lock=True)
            if inv is None or inv.status != "accepted" or inv.reminded_at is not None:
                continue
            inv.reminded_at = now
            p = service.get_pilot(db, inv.pilot_id)
            for uid in admins_to_tell(db, p.maker_id, human_admins(db, [inv.group_id]).get(inv.group_id, [])):
                notify(db, uid, "pilotmatch.reminder", "Your lab's pilot is ending: how did it go?",
                       "A short verdict helps the maker and other labs.", {"invite_id": inv.id, "actor_id": p.maker_id})
            done["reminded"] += 1
    return done


def metrics(db: Session, now: datetime | None = None) -> dict[str, Any]:
    """Counts only, over the last 180 days. Success = labs that finished with a verdict of "worked" or "partly"."""
    since = (aware(now) or utcnow()) - timedelta(days=180)
    pilots = dict(db.execute(select(PMPilot.status, func.count()).where(PMPilot.created_at >= since).group_by(PMPilot.status)).all())
    inv = dict(db.execute(select(PMInvite.status, func.count()).where(PMInvite.created_at >= since, PMInvite.status.not_in(list(UNSEEN))).group_by(PMInvite.status)).all())
    fb = dict(db.execute(select(PMFeedback.outcome, func.count()).where(PMFeedback.created_at >= since).group_by(PMFeedback.outcome)).all())
    return {"pilots": sum(pilots.values()), "pilots_opened": sum(n for s, n in pilots.items() if s != "draft"),
            "labs_invited": sum(inv.values()), "labs_accepted": inv.get("accepted", 0) + inv.get("completed", 0),
            "labs_declined": inv.get("declined", 0), "labs_no_answer": inv.get("expired", 0),
            "finished": inv.get("completed", 0), "worked": fb.get("worked", 0), "partly": fb.get("partly", 0),
            "did_not": fb.get("did_not", 0)}

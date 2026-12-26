"""Pre-screening: two personal agents compare what their owners allow AI to share, then each reports to its own human.

It runs in the background (background.py). The member who asked pays for all of it and it counts as one request toward
their rate limit, so nobody can use up another member's allowance. Nothing is ever sent or agreed on: it only informs.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import sideeffects
from agora.core.errors import BadRequest, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.notify import notify

from . import background, failures, ratelimit
from . import runtime as rt
from .approval_view import aware, iso, person_name
from .models import Prescreen
from .personal import _ask, _blocked, get_personal, require_personal, require_reachable

log = logging.getLogger("agora.agents")
MAX_PRESCREEN_TURNS = 4
GIVE_UP_AFTER = timedelta(minutes=30)  # a run that never finished (a crash) is shown as failed
NOT_TAKING_PART = "the other person's agent does not take part in pre-screening"
STOPPED = "The comparison stopped before it was finished. Please try again."


def _other_ready(db: Session, other_id: str):
    settings = rt.settings_or_none(db, other_id)
    agent = get_personal(db, other_id)
    if agent is None or settings is None or not settings.ai_opt_in or not settings.allow_prescreen:
        raise Forbidden(NOT_TAKING_PART)
    return agent


def start(db: Session, owner_id: str, other_id: str, turns: int = MAX_PRESCREEN_TURNS) -> Prescreen:
    """Check everything, take one rate slot, and run it in the background. Asking twice returns the one that runs."""
    if other_id == owner_id:
        raise BadRequest("cannot pre-screen yourself")
    if _blocked(db, owner_id, other_id):
        raise Forbidden(NOT_TAKING_PART)
    require_reachable(db, owner_id, other_id)
    mine = require_personal(db, owner_id)
    _other_ready(db, other_id)
    running = db.scalars(select(Prescreen).where(Prescreen.user_a == owner_id, Prescreen.user_b == other_id,
                                                 Prescreen.status == "running",
                                                 Prescreen.created_at > utcnow() - GIVE_UP_AFTER).limit(1)).first()
    if running is not None:
        return running
    ratelimit.take(db, ratelimit.key_for(mine.id, owner_id, "prescreen"))
    row = Prescreen(user_a=owner_id, user_b=other_id, turns=[], report_a={}, report_b={}, status="running", error="")
    db.add(row)
    db.flush()
    background.start(db, background.PRESCREEN, {"prescreen_id": row.id, "turns": max(2, min(turns, MAX_PRESCREEN_TURNS))},
                     key=f"{background.PRESCREEN}:{row.id}")
    return row


@sideeffects.handler(background.PRESCREEN, isolated=True)
def _run(db: Session, payload: dict) -> None:
    background.begin(db)
    ps = db.get(Prescreen, payload.get("prescreen_id") or "")
    if ps is None or ps.status != "running":
        return
    try:
        _compare(db, ps, int(payload.get("turns") or MAX_PRESCREEN_TURNS))
    except Exception as exc:  # noqa: BLE001 - stored in plain words for the member; the log gets the type only
        log.warning("a pre-screen did not finish (%s)", type(exc).__name__)
        if background.owns_transaction(db):
            db.rollback()
            ps = db.get(Prescreen, payload["prescreen_id"])
            if ps is None:
                return
        ps.status, ps.error = "failed", failures.plain(exc if isinstance(exc, HTTPException) else failures.unavailable(exc))[:300]
        notify(db, ps.user_a, "agents.prescreen", "Your AI agent could not finish a comparison", "", {"prescreen_id": ps.id})
        db.flush()


def _compare(db: Session, ps: Prescreen, turns: int) -> None:
    owner_id, other_id = ps.user_a, ps.user_b
    require_reachable(db, owner_id, other_id)  # a block or an opt-out since the request ends it here
    a, b = require_personal(db, owner_id), _other_ready(db, other_id)
    prof = {uid: json.dumps(rt.shareable_profile(db, uid), ensure_ascii=False) for uid in (owner_id, other_id)}
    said: list[dict] = []
    for i in range(turns):
        speaker, me = (a, owner_id) if i % 2 == 0 else (b, other_id)
        blocks = [("your owner's shareable profile", prof[me])] + [
            (f"message from {'your own earlier turn' if t['agent_id'] == speaker.id else 'the other agent'}", t["text"]) for t in said]
        text = _ask(db, speaker, "prescreen_turn", "You are pre-screening a possible research connection with another person's "
                    "agent. In 2-4 sentences, share relevant work and goals from your owner's shareable profile and respond "
                    "to the other agent. Do not make commitments or send requests.", blocks, 400, payer_id=owner_id, count_rate=False)
        said.append({"agent_id": speaker.id, "text": text[:1500]})
    reports = {}
    for agent, me in ((a, owner_id), (b, other_id)):
        blocks = [("your owner's shareable profile", prof[me])] + [("pre-screen conversation", "\n".join(
            f"{'you' if t['agent_id'] == agent.id else 'other agent'}: {t['text']}" for t in said))]
        text = _ask(db, agent, "prescreen_report", "Privately tell your owner whether this connection looks worth it. "
                    "Start with 'Verdict: worth it' or 'Verdict: not now', then say why in 2-3 sentences.", blocks, 400,
                    payer_id=owner_id, count_rate=False)
        reports[me] = {"worth_it": verdict(text), "text": text}
    ps.turns, ps.report_a, ps.report_b, ps.status, ps.error = said, reports[owner_id], reports[other_id], "done", ""
    db.flush()
    for agent, me in ((a, owner_id), (b, other_id)):
        if me == owner_id or not _told_today(db, ps):
            notify(db, me, "agents.prescreen", "Your AI agent pre-screened a possible connection", "", {"prescreen_id": ps.id})
        rt.audit(db, agent, "prescreen.done", actor_id=owner_id, detail={"prescreen_id": ps.id, "turns": len(said)})


def _told_today(db: Session, ps: Prescreen) -> bool:
    """The other person already heard about a comparison with this same member in the last day (the list has them all)."""
    return db.scalar(select(Prescreen.id).where(Prescreen.user_a == ps.user_a, Prescreen.user_b == ps.user_b, Prescreen.id != ps.id,
                                                Prescreen.status == "done", Prescreen.created_at > utcnow() - timedelta(days=1)).limit(1)) is not None


def verdict(text: str) -> bool | None:
    """True "worth it", False "not now"/"not worth it", None when the report does not say."""
    m = re.search(r"verdict\W{0,6}(not\b|no\b|worth\b)", text[:300], re.IGNORECASE)
    return None if m is None else m.group(1).lower() == "worth"


def get(db: Session, viewer_id: str, prescreen_id: str) -> Prescreen:
    ps = db.get(Prescreen, prescreen_id)
    if ps is None or viewer_id not in (ps.user_a, ps.user_b) or (viewer_id == ps.user_b and ps.status != "done"):
        raise NotFound("not found")
    return ps


def mine(db: Session, viewer_id: str, limit: int = 50) -> list[Prescreen]:
    """The ones I asked for, and finished ones my agent took part in."""
    return list(db.scalars(select(Prescreen).where((Prescreen.user_a == viewer_id) | (
        (Prescreen.user_b == viewer_id) & (Prescreen.status == "done"))).order_by(Prescreen.created_at.desc()).limit(limit)))


def view(db: Session, ps: Prescreen, viewer_id: str, full: bool = True) -> dict:
    """Each human sees only their own agent's report (and the shared turns)."""
    is_a = viewer_id == ps.user_a
    if not is_a and viewer_id != ps.user_b:
        raise NotFound("not found")
    other = ps.user_b if is_a else ps.user_a
    status, error = ps.status, ps.error or None
    started = aware(ps.created_at)
    if status == "running" and started is not None and started < utcnow() - GIVE_UP_AFTER:
        status, error = "failed", STOPPED
    out = {"id": ps.id, "status": status, "error": error, "with_user_id": other,
           "with_name": person_name(db, other, viewer_id) or "A member who is not available", "started_by_me": is_a,
           "report": (ps.report_a if is_a else ps.report_b) or {}, "created_at": iso(ps.created_at)}
    if full:
        # Turns alternate and the agent of the member who asked speaks first.
        out["turns"] = [{**t, "speaker": "mine" if (i % 2 == 0) == is_a else "theirs"} for i, t in enumerate(ps.turns or [])]
    return out

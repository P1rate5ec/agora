"""Score: a model owner's group and a private-data owner's group meet on Neutral Ground; only an agreed,
schema-checked, numbers-only score sheet comes out, after both sign; then the ground is wiped."""
from __future__ import annotations

import json
import os
import re
from datetime import timedelta
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.groups import is_member
from agora.core.ids import utcnow

from . import ground, sheet
from .access import _locked, _require_open, _sides, get, is_overdue, lock, shown_to
from .files import MAX_FILES, side_ready, stage_input, submit_manifest
from .models import ScoreProposal
from .parties import admin_side, admins, group_of, open_group, reachable_admins, side_of, tell
from .scorer import SheetRejected, availability, get_scorer
from .view import public_dict, released, to_dict

__all__ = ["MAX_FILES", "lock", "public_dict", "released", "shown_to", "stage_input", "submit_manifest", "to_dict"]
MAX_PRICE_MINOR = 100_000_000


def max_runs_per_pair() -> int:
    return int(os.environ.get("AGORA_SCORE_MAX_RUNS_PER_PAIR", "3"))


def max_attempts_per_pair() -> int:
    """Runs that gave no valid sheet still tell both sides one small thing (which way it failed), so they are capped."""
    return int(os.environ.get("AGORA_SCORE_MAX_ATTEMPTS_PER_PAIR", "10"))


def proposal_days() -> int:
    return max(1, int(os.environ.get("AGORA_SCORE_PROPOSAL_DAYS", "30")))


def pair_key(a: str, b: str) -> str:
    return "|".join(sorted([a, b]))


def _check_available() -> None:
    a = availability()
    if not a["available"]:
        raise HTTPException(status_code=503, detail=a["text"])


def payments_available() -> bool:
    from agora.core import release

    return release.is_running("escrow")


def _clean_text(text: str, limit: int, what: str) -> str:
    from agora.modules.moderation import api as mod_api

    out = " ".join(text.split())
    if not out or len(out) > limit or not out.isprintable():
        raise BadRequest(f"{what} must be 1 to {limit} ordinary characters")
    if not mod_api.check_text(out)[0]:
        raise BadRequest(f"{what} cannot be sent; please reword it")
    return out


# ---- agree -----------------------------------------------------------------------------------------------
def propose(db: Session, user_id: str, model_group_id: str, data_group_id: str, title: str, metrics: list[str],
            schema: dict, visibility: str = "parties", price_minor: int = 0, currency: str = "USD") -> ScoreProposal:
    from agora.modules.moderation import api as mod_api

    if model_group_id == data_group_id:
        raise BadRequest("two different parties are needed")
    mine = [g for g in (model_group_id, data_group_id) if is_member(db, g, user_id)]
    if not mine:
        raise Forbidden("you must belong to one of the two parties")
    if len(mine) == 2:
        raise BadRequest("you belong to both groups; ask somebody who is only in one of them to propose this")
    for g in (model_group_id, data_group_id):
        open_group(db, g)
    if visibility not in ("parties", "public"):
        raise BadRequest("visibility must be parties or public")
    if not metrics or len(metrics) > 12:
        raise BadRequest("1 to 12 metrics")
    if not 0 <= price_minor <= MAX_PRICE_MINOR or not re.fullmatch(r"[A-Z]{3}", currency):
        raise BadRequest("the price or currency is not valid")
    if price_minor and not payments_available():
        raise BadRequest("payments are not available here yet; propose it without a price")
    if not mod_api.allow_action(db, user_id, "score.propose", 10, 86400):
        raise HTTPException(status_code=429, detail="too many score proposals today")
    theirs = data_group_id if mine[0] == model_group_id else model_group_id
    reachable_admins(db, user_id, theirs)
    _check_available()
    try:
        clean = sheet.validate_schema(schema)
    except (ValueError, TypeError) as exc:
        raise BadRequest(str(exc)) from exc
    p = ScoreProposal(model_group_id=model_group_id, data_group_id=data_group_id, proposed_by=user_id,
                      title=_clean_text(title, 200, "the title"), pair_key=pair_key(model_group_id, data_group_id),
                      metrics=[_clean_text(str(m), 80, "a metric") for m in metrics], sheet_schema=clean,
                      visibility=visibility, price_minor=price_minor, currency=currency, asked_by=mine[0],
                      expires_at=utcnow() + timedelta(days=proposal_days()))
    db.add(p)
    db.flush()
    events.publish(db, "score.proposed", {"proposal_id": p.id, "model_group_id": model_group_id,
                                          "data_group_id": data_group_id})
    if user_id in admins(db, mine[0]):
        _record_approval(db, p, mine[0], user_id)
    else:
        tell(db, p, "score.proposed", "A member wants your group to propose a score", [side_of(p, mine[0])])
    db.flush()
    return p


def _record_approval(db: Session, p: ScoreProposal, side: str, user_id: str) -> None:
    p.approvals = {**(p.approvals or {}), side: user_id}
    if side == p.asked_by:  # now, and only now, the other group hears about it
        other = "data" if side == p.model_group_id else "model"
        reachable_admins(db, user_id, group_of(p, other))
        tell(db, p, "score.proposed", "Another group proposes a score", [other])


def _pair_usage(db: Session, key: str) -> tuple[int, int]:
    """(sheets produced, runs started) by these two groups together. The caller holds the pair lock."""
    rows = db.execute(select(ScoreProposal.sheet_sha256, ScoreProposal.attempts)
                      .where(ScoreProposal.pair_key == key)).all()
    return sum(1 for sha, _n in rows if sha), sum(n or 0 for _sha, n in rows)


def _check_caps(db: Session, p: ScoreProposal) -> None:
    sheets, attempts = _pair_usage(db, p.pair_key)
    if sheets >= max_runs_per_pair():
        raise Conflict("run cap reached for this pair of parties (limits repeated probing)")
    if attempts >= max_attempts_per_pair():
        raise Conflict("too many runs for this pair of parties (limits repeated probing)")


def approve(db: Session, pid: str, user_id: str) -> ScoreProposal:
    p, side = _locked(db, pid, user_id, pair=True)
    if p.status != "proposed" or is_overdue(p):
        raise Conflict("not awaiting approval")
    if side in (p.approvals or {}):
        return p
    for g in _sides(p):
        open_group(db, g)
    _check_available()
    _record_approval(db, p, side, user_id)
    if set(p.approvals) == set(_sides(p)):
        _check_caps(db, p)
        _stand_in(db, p, side, user_id)
        _make_deal(db, p)
        _open(db, p, user_id)
    db.flush()
    return p


def _stand_in(db: Session, p: ScoreProposal, side: str, user_id: str) -> None:
    """The room is opened in the name of one admin of each group. Whoever agreed first may have left since, or may not
    be in contact with `user_id`: then another admin of that group stands in. One answer for every reason why nobody
    can. A priced score is a deal with one person, so nobody stands in there."""
    from agora.modules.moderation import api as mod_api

    other = p.data_group_id if side == p.model_group_id else p.model_group_id
    first = p.approvals[other]
    people = [u for u in sorted(admins(db, other), key=lambda u: u != first)
              if not is_member(db, side, u) and mod_api.may_reach(db, user_id, u)]
    if not people:
        raise Conflict("this group cannot take part right now")
    if people[0] != first:
        if p.price_minor > 0:
            raise Conflict("the person who agreed for the other group can no longer take part; propose it again")
        p.approvals = {**p.approvals, other: people[0]}


def _open(db: Session, p: ScoreProposal, user_id: str) -> None:
    with ground.acting(db):
        s = ground.call(db, "open_session", p.model_group_id, p.data_group_id, p.approvals[p.model_group_id],
                        f"Score: {p.title}", {"score_proposal_id": p.id})
        p.session_id = s["session_id"]
        opened = ground.call(db, "accept_session", p.session_id, p.approvals[p.data_group_id])
    if opened["status"] != "open":
        raise HTTPException(status_code=503, detail="the sealed room could not be prepared; try again later")
    p.status = "open"
    p.expires_at = _when(opened.get("expires_at"))
    events.publish(db, "score.opened", {"proposal_id": p.id, "session_id": p.session_id})
    tell(db, p, "score.opened", "Both groups agreed to a score; it is time to add your files", skip=(user_id,))


def _when(value: str | None) -> Any:
    from datetime import datetime

    return datetime.fromisoformat(value) if value else None


def _make_deal(db: Session, p: ScoreProposal) -> None:
    """The agreed price becomes an escrow draft both people still have to sign. No deal, no session: a price that
    silently disappears would be worse than an error."""
    if p.price_minor <= 0:
        return
    if not payments_available():
        raise Conflict("payments are not available here right now, so this priced score cannot start")
    from agora.modules.escrow import api as escrow_api

    deal = escrow_api.create_deal(db, created_by=p.approvals[p.model_group_id], seller_id=p.approvals[p.data_group_id],
                                  title=f"Score: {p.title}"[:200], buyer_group_id=p.model_group_id,
                                  milestones=[{"amount_minor": p.price_minor, "description": "Score sheet released",
                                               "condition": "both_sign_off"}],
                                  purpose="other", currency=p.currency)
    p.deal_id = deal["id"]


def reject(db: Session, pid: str, user_id: str) -> ScoreProposal:
    """Either side says no while it is only a proposal (for the asking side: withdraws it)."""
    get(db, pid, user_id)
    p = lock(db, pid)
    if p is None or p.status != "proposed":
        raise Conflict("not awaiting approval")
    if user_id == p.proposed_by:
        side = p.asked_by
    else:
        side = admin_side(db, p, user_id)
    withdrawn = side == p.asked_by
    p.status = "cancelled" if withdrawn else "rejected"
    p.expires_at = None
    if not withdrawn or p.asked_by in (p.approvals or {}):
        other = "data" if side == p.model_group_id else "model"
        tell(db, p, "score.closed", "A score proposal was withdrawn" if withdrawn else "A score proposal was declined",
             [other])
    return p


# ---- run -------------------------------------------------------------------------------------------------
def run(db: Session, pid: str, user_id: str) -> ScoreProposal:
    """One run. `SheetRejected` means it ran without an acceptable sheet: the caller must commit, not roll back, so
    the attempt counts (the router answers 409 without raising)."""
    p, _mine = _locked(db, pid, user_id, pair=True)
    _require_open(p)
    if set(p.manifests or {}) != set(_sides(p)):
        raise Conflict("both sides must seal their manifests first")
    _check_available()
    scorer = get_scorer()
    if hasattr(scorer, "score_on_ground") and not all(side_ready(p, g) for g in _sides(p)):
        raise Conflict("both groups have to upload every file they listed first")
    _check_caps(db, p)
    p.attempts = (p.attempts or 0) + 1
    try:
        with ground.acting(db):
            _score(db, p, user_id, scorer)
    except SheetRejected:
        events.publish(db, "score.sheet_rejected", {"proposal_id": p.id})
        db.flush()
        raise
    p.status = "scored"
    tell(db, p, "score.scored", "A score sheet is waiting for your group's signature", skip=(user_id,))
    db.flush()
    return p


def _score(db: Session, p: ScoreProposal, user_id: str, scorer: Any) -> None:
    if hasattr(scorer, "score_on_ground"):  # the sheet stays on the ground as a pending 2-of-2 export
        held = scorer.score_on_ground(db, p.session_id or "", user_id, p.sheet_schema)
        p.sheet, p.sheet_sha256, p.export_id = None, held["sha256"], held["export_id"]
        return
    raw = scorer.score(p.session_id or "", p.metrics, p.sheet_schema)
    try:
        clean = sheet.validate_sheet(p.sheet_schema, raw)
    except ValueError as exc:
        raise SheetRejected(f"score sheet rejected: {exc}") from exc
    p.sheet, p.sheet_sha256 = clean, sheet.sha256(clean)
    exp = ground.call(db, "request_export", p.session_id, user_id, f"score-sheet-{p.id}.json", p.sheet_sha256,
                      "Score sheet (numbers only)")
    p.export_id = exp["export_id"]


# ---- sign, release, wipe ---------------------------------------------------------------------------------
def sign(db: Session, pid: str, user_id: str, sheet_sha256: str | None = None) -> ScoreProposal:
    p, _mine = _locked(db, pid, user_id)
    if p.status != "scored":
        raise Conflict("no sheet awaiting signatures")
    if sheet_sha256 is not None and sheet_sha256.lower() != p.sheet_sha256:
        raise Conflict("this is not the sheet you looked at; open it again")
    with ground.acting(db):
        ground.call(db, "sign_export", p.export_id, user_id)
    if ground.ng().export_is_released(db, p.export_id):
        settle_release(db, p, user_id)
        wipe(db, p.id, user_id)
    else:
        tell(db, p, "score.scored", "The other group signed the score sheet; it is waiting for yours",
             [s for s in ("model", "data") if group_of(p, s) != _mine])
    db.flush()
    return p


def settle_release(db: Session, p: ScoreProposal, reader_id: str) -> None:
    """Both groups signed: take the sheet from the ground, check it once more, and release it. If it does not match
    what was signed nothing is shown and the proposal ends as `failed`."""
    if p.status != "scored":
        return
    if p.sheet is None:
        try:
            _name, data = ground.ng().released_output(db, p.export_id, reader_id)
            clean = sheet.validate_sheet(p.sheet_schema, json.loads(data))
            if sheet.sha256(clean) != p.sheet_sha256:
                raise ValueError("sheet does not match the signed hash")
            p.sheet = clean
        except (ValueError, TypeError, KeyError, Conflict, NotFound):
            p.status = "failed"
            events.publish(db, "score.sheet_rejected", {"proposal_id": p.id})
            tell(db, p, "score.closed", "A score sheet did not pass its last check, so nothing was released")
            return
    p.status = "released"
    events.publish(db, "score.released", {"proposal_id": p.id, "sheet_sha256": p.sheet_sha256,
                                          "visibility": p.visibility})
    tell(db, p, "score.released", "A score sheet was signed by both groups and released")


def wipe(db: Session, pid: str, user_id: str) -> ScoreProposal:
    p, _mine = _locked(db, pid, user_id)
    if p.status not in ("open", "scored", "released", "failed") or not p.session_id:
        raise Conflict("there is nothing to wipe")
    if ground.call(db, "session_status", p.session_id)["status"] != "wiped":
        with ground.acting(db):
            room = ground.call(db, "wipe", p.session_id, user_id)
        if room["status"] != "wiped":  # closed, but not confirmed erased: the ground's job tries again and tells us
            db.flush()
            return p
    after_wipe(db, p, user_id)
    return p


def after_wipe(db: Session, p: ScoreProposal, actor_id: str | None) -> None:
    """The room is gone. A sheet that was never released goes with it."""
    kept = p.status in ("released", "failed")
    if p.status != "released":
        p.sheet = None
    if p.status != "failed":
        p.status = "wiped"
    p.expires_at = None
    p.files = {g: [{**f, "staged": False} for f in fs] for g, fs in (p.files or {}).items()}
    events.publish(db, "score.wiped", {"proposal_id": p.id, "session_id": p.session_id})
    if not kept:
        tell(db, p, "score.closed", "A score was ended and everything in the sealed room was erased",
             skip=(actor_id,))
    db.flush()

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
from .models import ScoreProposal
from .parties import admin_side, group_of, open_group, reachable_admins, side_of, tell
from .scorer import SheetRejected, availability, get_scorer
from .view import public_dict, released, to_dict

__all__ = ["public_dict", "released", "to_dict"]
FILE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,119}")
HEX64 = re.compile(r"[0-9a-f]{64}")
MAX_FILES = 50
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


def _sides(p: ScoreProposal) -> tuple[str, str]:
    return p.model_group_id, p.data_group_id


def get(db: Session, pid: str, user_id: str) -> ScoreProposal:
    """The proposal, for members of either group. The invited group sees it once the asking group stands behind it."""
    p = db.get(ScoreProposal, pid)
    if p is None or not any(is_member(db, g, user_id) and shown_to(p, g) for g in _sides(p)):
        raise NotFound("score proposal not found")
    return p


def shown_to(p: ScoreProposal, group_id: str) -> bool:
    return group_id == (p.asked_by or group_id) or p.asked_by in (p.approvals or {})


def lock(db: Session, pid: str) -> ScoreProposal | None:
    return db.execute(select(ScoreProposal).where(ScoreProposal.id == pid).with_for_update()
                      .execution_options(populate_existing=True)).scalar_one_or_none()


def _locked(db: Session, pid: str, user_id: str) -> tuple[ScoreProposal, str]:
    """(freshly read and locked proposal, the group the caller acts for)."""
    get(db, pid, user_id)
    p = lock(db, pid)
    if p is None:
        raise NotFound("score proposal not found")
    return p, admin_side(db, p, user_id)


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
    if user_id in _admins(db, mine[0]):
        _record_approval(db, p, mine[0], user_id)
    else:
        tell(db, p, "score.proposed", "A member wants your group to propose a score", [side_of(p, mine[0])])
    db.flush()
    return p


def _admins(db: Session, group_id: str) -> list[str]:
    from .parties import admins

    return admins(db, group_id)


def _record_approval(db: Session, p: ScoreProposal, side: str, user_id: str) -> None:
    p.approvals = {**(p.approvals or {}), side: user_id}
    if side == p.asked_by:  # now, and only now, the other group hears about it
        other = "data" if side == p.model_group_id else "model"
        reachable_admins(db, user_id, group_of(p, other))
        tell(db, p, "score.proposed", "Another group proposes a score", [other])


def _pair_usage(db: Session, key: str) -> tuple[int, int]:
    """(sheets produced, runs started) by these two groups together. Locks their proposals: two runs take turns."""
    rows = db.execute(select(ScoreProposal).where(ScoreProposal.pair_key == key).order_by(ScoreProposal.id)
                      .with_for_update()).scalars().all()
    return sum(1 for r in rows if r.sheet_sha256), sum(r.attempts or 0 for r in rows)


def _check_caps(db: Session, p: ScoreProposal) -> None:
    sheets, attempts = _pair_usage(db, p.pair_key)
    if sheets >= max_runs_per_pair():
        raise Conflict("run cap reached for this pair of parties (limits repeated probing)")
    if attempts >= max_attempts_per_pair():
        raise Conflict("too many runs for this pair of parties (limits repeated probing)")


def approve(db: Session, pid: str, user_id: str) -> ScoreProposal:
    p, side = _locked(db, pid, user_id)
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
        _make_deal(db, p)
        _open(db, p, user_id)
    db.flush()
    return p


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


def is_overdue(p: ScoreProposal) -> bool:
    from .view import aware

    at = aware(p.expires_at)
    return at is not None and at <= utcnow()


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


# ---- files -----------------------------------------------------------------------------------------------
def submit_manifest(db: Session, pid: str, user_id: str, group_id: str, items: list[dict]) -> ScoreProposal:
    """List the files your group will use, by name and hash. The other side only learns when you are ready."""
    p, mine = _locked(db, pid, user_id)
    _require_open(p)
    if group_id not in _sides(p):
        raise BadRequest("group is not a party")
    if group_id != mine:
        raise Forbidden("you can only add files for your own group")
    have = {f["name"]: f for f in (p.files or {}).get(group_id, [])}
    fresh = []
    for it in items:
        name, sha = str(it.get("name", "")), str(it.get("sha256", "")).lower()
        if not FILE_NAME.fullmatch(name):
            raise BadRequest("file names may use letters, digits, dots, dashes and underscores")
        if not HEX64.fullmatch(sha):
            raise BadRequest("each file needs its SHA-256")
        if have.get(name, {}).get("sha256") != sha:
            have[name] = {"name": name, "sha256": sha, "staged": False}
            fresh.append({"name": name, "sha256": sha})
    if len(have) > MAX_FILES:
        raise BadRequest(f"at most {MAX_FILES} files for each group")
    if fresh:
        ground.call(db, "submit_manifest", p.session_id, group_id, user_id, fresh)
    p.files = {**(p.files or {}), group_id: sorted(have.values(), key=lambda f: f["name"])}
    p.manifests = {**(p.manifests or {}), group_id: len(have)}
    db.flush()
    return p


def stage_input(db: Session, pid: str, user_id: str, group_id: str, name: str, data: bytes) -> dict:
    p, mine = _locked(db, pid, user_id)
    _require_open(p)
    if group_id not in _sides(p):
        raise BadRequest("group is not a party")
    if group_id != mine:
        raise Forbidden("you can only add files for your own group")
    if not data:
        raise BadRequest("the file is empty")
    out = ground.call(db, "stage_input", p.session_id, group_id, user_id, name, data)
    files = [{**f, "staged": True} if f["name"] == name and f["sha256"] == out["sha256"] else f
             for f in (p.files or {}).get(group_id, [])]
    was_ready = side_ready(p, group_id)
    p.files = {**(p.files or {}), group_id: files}
    if side_ready(p, group_id) and not was_ready and all(side_ready(p, g) for g in _sides(p)):
        tell(db, p, "score.ready", "Both groups added their files; the score can run", skip=(user_id,))
    return out


def side_ready(p: ScoreProposal, group_id: str) -> bool:
    """Files listed, and (when a real program runs) every one of them uploaded, the program itself included."""
    from .view import side_ready as ready

    return ready(p, group_id)


def _require_open(p: ScoreProposal) -> None:
    if p.status != "open":
        raise Conflict("session not open")
    if is_overdue(p):
        raise Conflict("this score ran out of time")


# ---- run -------------------------------------------------------------------------------------------------
def run(db: Session, pid: str, user_id: str) -> ScoreProposal:
    """One run. `SheetRejected` means it ran without an acceptable sheet: the caller must commit, not roll back, so
    the attempt counts (the router answers 409 without raising)."""
    p, _mine = _locked(db, pid, user_id)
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
    if ground.call(db, "session_status", p.session_id)["status"] == "open":
        with ground.acting(db):
            ground.call(db, "wipe", p.session_id, user_id)  # raises when the ground could not be destroyed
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

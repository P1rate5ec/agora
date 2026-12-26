"""What each viewer sees: the record, whose turn it is, and the actions open to them."""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import release

from . import circle, negotiate, outcome
from . import common as c
from .models import SIDispute, SIResponse

log = logging.getLogger("agora.settleit")
DISCLAIMER = ("Settle It is a structured way to run one agreed test. It declares no winner beyond the criteria both parties "
              "signed in advance. It is not legal advice and not arbitration; there is no betting and no scoreboard.")


def _name(db: Session, uid: str | None, viewer: str | None, public: bool, label: str) -> str:
    if not uid or uid.startswith("deleted"):
        return "Deleted account"
    from agora.modules.profile import api as profile

    if public:
        try:
            p = profile.persona_for(db, uid)
            if p and p.get("pen_name"):
                return str(p["pen_name"])
        except Exception:  # noqa: BLE001
            log.debug("persona unavailable")
        return label
    return profile.visible_names(db, [uid], viewer or uid).get(uid) or label


def steps(db: Session, d: SIDispute, user_id: str) -> dict[str, Any]:
    """{"actions": what this viewer can do, "waiting_on": who must act next ("A", "B", "runner"), "turn"}."""
    acts: list[str] = []
    waiting: list[str] = []
    party = c.is_party(d, user_id)
    me = c.slot(d, user_id) if party else "runner"
    slots = {"A": d.party_a_id, "B": d.party_b_id}
    frozen = c.frozen(db, d) if d.status in c.OPEN_STATES else False
    if d.status == "invited":
        waiting = ["B"]
        if me == "B":
            acts += ["decline"] + ([] if frozen else ["accept"])
    elif d.status == "negotiating":
        missing = [s for s, u in slots.items() if not c.complete(c.claim_of(db, d.id, u))]
        t = c.test_of(db, d.id, d.current_version) if d.current_version else None
        if missing:
            waiting = missing
        elif t is None:
            waiting = ["A", "B"]
        else:
            waiting = [s for s, u in slots.items() if u not in t.signed_by]
        if party and not frozen:
            acts.append("write_claim")
            if not missing:
                acts.append("propose_test")
                if t:
                    acts.append("unsign" if user_id in t.signed_by else "sign")
    elif d.status == "sealed":
        if d.lab_user_id:
            waiting = [s for s, u in slots.items() if u not in d.lab_approved_by]
            if party:
                acts += ([] if frozen or user_id in d.lab_approved_by else ["approve_runner"]) + ["reject_runner"]
        else:
            waiting = ["A", "B"]
            if party and not frozen:
                acts.append("choose_runner")
    elif d.status == "lab_pending":
        waiting = ["runner"]
        if party:
            acts.append("reject_runner")
        elif user_id == d.lab_user_id:
            acts += ["decline_run"] + ([] if frozen else ["accept_run"])
    elif d.status == "running":
        waiting = [c.slot(d, d.lab_user_id or "") if c.party_runs(d) else "runner"]
        if user_id == d.lab_user_id:
            acts.append("submit_result")
            if not party:
                acts.append("step_down")
        if party:
            if d.cancel_requested_by and d.cancel_requested_by != user_id:
                acts += ["agree_stop", "keep_running"]
                waiting = [me]
            elif d.cancel_requested_by:
                acts.append("keep_running")
            else:
                acts.append("withdraw" if frozen or c.overdue(d) else "request_stop")
            if c.overdue(d) and not c.party_runs(d):
                acts.append("reject_runner")
    elif d.status == "resulted":
        r = c.result_of(db, d.id)
        state = outcome.standing(d, r) if r else "no_answer"
        answers = (r.answers or {}) if r else {}
        if state == "waiting":
            waiting = [s for s in slots if s not in answers]
        if party and r:
            mine = answers.get(me, {}).get("verdict")
            if state != "no_answer":
                acts += [a for a, v in (("acknowledge", "acknowledged"), ("contest", "contested")) if mine != v]
            has = db.execute(select(SIResponse.id).where(SIResponse.dispute_id == d.id, SIResponse.user_id == user_id)).first()
            if not has and not c.frozen(db, d):
                acts.append("respond")
            if c.publish_flag() and not d.publish_blocked:
                acts.append("unpublish" if user_id in d.publish_consent else "publish")
    if party and d.status in ("negotiating", "sealed", "lab_pending") or (d.status == "invited" and me == "A"):
        acts.append("withdraw")
    if me in waiting:
        turn = "you" if len(waiting) == 1 or d.status in ("negotiating", "resulted", "sealed") else "either"
        if len(waiting) == 2 and d.status in ("negotiating", "sealed") and not d.lab_user_id:
            turn = "you" if d.status == "negotiating" and missing else "either"  # each writes their own claim
    elif waiting:
        turn = "runner" if waiting == ["runner"] else "other"
    else:
        turn = "none"
    return {"actions": acts, "waiting_on": waiting, "turn": turn}


def brief(db: Session, d: SIDispute, viewer: str) -> dict[str, Any]:
    third = bool(d.lab_user_id) and not c.party_runs(d)
    mine = c.is_party(d, viewer)
    return {
        "id": d.id, "topic": d.topic, "status": d.status, "party_a_id": d.party_a_id, "party_b_id": d.party_b_id,
        "current_version": d.current_version, "sealed_version": d.sealed_version, "seal_id": d.seal_id,
        "lab_user_id": d.lab_user_id, "lab_approved_by": d.lab_approved_by,
        "escrow_deal_id": d.escrow_deal_id if mine or third else None, "escrow_note": d.escrow_note,
        "publish_consent": d.publish_consent,
        "you": c.slot(d, viewer) if mine else "runner",
        "names": {"A": _name(db, d.party_a_id, viewer, False, "Party A"),
                  "B": _name(db, d.party_b_id, viewer, False, "Party B"),
                  "runner": _name(db, d.lab_user_id, viewer, False, "Runner") if d.lab_user_id else None},
        "runner_is": (c.slot(d, d.lab_user_id) if c.party_runs(d) else "third") if d.lab_user_id else None,
        "runner_known_to": list(d.lab_known_by or []),
        # only to the side it is about, before they agree: the other side is never told about it by us
        "you_know_runner": bool(mine and d.status == "sealed" and circle.invited(d) and c.slot(d, viewer) not in d.lab_known_by
                                and circle.knows(db, viewer, d.lab_user_id or "")),
        "fee": {"amount_minor": d.fee_minor, "currency": d.fee_currency} if d.fee_minor else None,
        "deadline_at": c.aware(d.deadline_at).isoformat() if d.deadline_at else None,
        "overdue": c.overdue(d), "cancel_requested_by": c.slot(d, d.cancel_requested_by) if d.cancel_requested_by else None,
        "created_at": d.created_at.isoformat(), **steps(db, d, viewer),
    }


def page(db: Session, d: SIDispute, viewer: str | None = None, public: bool = False) -> dict[str, Any]:
    shown = d.status in ("sealed", "lab_pending", "running", "resulted") or c.both_submitted(db, d)
    claims = {}
    for uid, label in ((d.party_a_id, "A"), (d.party_b_id, "B")):
        x = c.claim_of(db, d.id, uid)
        visible = shown or uid == viewer
        claims[label] = {"name": _name(db, uid, viewer, public, f"Party {label}"),
                         "claim": x.claim if x and visible else "",
                         "would_change_mind": x.would_change_mind if x and visible else "",
                         "prediction": x.prediction if x and visible else "",
                         "submitted": c.complete(x), "hidden": not visible, "revised": bool(x and x.revised)}
    version = d.sealed_version or d.current_version
    t = c.test_of(db, d.id, version) if version else None
    who = {d.party_a_id: "A", d.party_b_id: "B"}
    test = None
    if t:
        test = {"version": t.version, "protocol": t.protocol, "outcomes": t.success_criteria}
    r = c.result_of(db, d.id)
    res = None
    if r and t:
        answers = r.answers or {}
        res = {"outcome": r.outcome, "outcome_means": t.success_criteria.get(r.outcome), "observations": r.observations,
               "evidence_url": r.evidence_url, "data_sha256": r.data_sha256, "sha256": r.sha256, "seal_id": r.seal_id,
               "standing": outcome.standing(d, r), "answers": answers,
               "answer_by": c.aware(r.answer_by).isoformat() if r.answer_by else None}
    resp = db.execute(select(SIResponse).where(SIResponse.dispute_id == d.id).order_by(SIResponse.created_at)).scalars().all()
    return {
        "id": d.id, "topic": d.topic, "status": d.status, "source_kind": d.source_kind, "claims_and_predictions": claims,
        "agreed_test": ({**test, "sealed_sha256": d.seal_sha256, "seal_id": d.seal_id} if test and d.sealed_version else None),
        "proposed_test": ({**test, "proposed_by": who.get(t.proposed_by, "?"),
                           "signed_by": [who[u] for u in t.signed_by if u in who],
                           "agreement": negotiate.agreement(db, d, t) if viewer else None}
                          if t and test and not d.sealed_version else None),
        "result": res, "runner_known_to": list(d.lab_known_by or []),
        "responses": [{"party": who.get(x.user_id, "?"), "text": x.text} for x in resp if x.text],
        "neutral_lab": {"escrow_deal_id": d.escrow_deal_id} if d.lab_user_id and not public else None,
        "paid_available": release.is_running("escrow"), "publish_available": c.publish_flag(), "taken_down": bool(d.publish_blocked) and not public,
        "note": "No winner is declared beyond the pre-agreed criteria. " + DISCLAIMER,
    }

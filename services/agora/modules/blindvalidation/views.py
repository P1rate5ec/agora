"""What each side is shown: the study, whose turn it is, and what the viewer can do now."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from agora.core.errors import NotFound

from .common import PAYMENT_RULE, PUBLISH_RULE, UNPAID_RULE, aware, get_study, iso, paid_available, role_of
from .lifecycle import INVITE_DAYS
from .models import ENDED, BvStudy
from .opening import OPEN_DAYS, PUBLISH_DAYS, _payloads
from .service import CURRENCIES, DEFAULT_RESULT_DAYS, MAX_RESULT_DAYS

LIST_LIMIT = 200
PAGE = 20


def _ready(s: BvStudy) -> bool:
    return not s.price_minor or s.funded_at is not None


def waiting_on(s: BvStudy) -> str | None:
    if s.state in ("draft", "prediction_sealed", "lab_accepted", "result_in"):
        return "team"
    if s.state in ("lab_invited", "protocol_sealed"):
        return "lab"
    if s.state == "protocol_agreed":
        return "lab" if _ready(s) else "team"
    return None


def actions(s: BvStudy, role: str) -> list[str]:
    """Codes of what `role` can do now (the screen shows exactly these)."""
    team: dict[str, list[str]] = {
        "draft": ["seal_prediction", "set_deadline", "cancel"],
        "prediction_sealed": ["invite_lab", "set_deadline", "cancel"],
        "lab_invited": ["withdraw_invitation", "set_deadline", "cancel"],
        "lab_accepted": ["send_protocol", "set_deadline", "cancel"],
        "protocol_sealed": ["send_protocol", "set_deadline", "cancel"],
        "protocol_agreed": ["fund", "cancel"] if not _ready(s) else ([] if s.price_minor else ["set_deadline"]),
        "result_in": ["open_prediction"],
    }
    lab: dict[str, list[str]] = {
        "lab_invited": ["accept", "decline"], "lab_accepted": ["withdraw"],
        "protocol_sealed": ["agree_protocol", "request_changes", "withdraw"],
        "protocol_agreed": (["submit_result"] if _ready(s) else []) + ["withdraw"],
    }
    if s.state == "opened":
        out = ["add_reading"]
        if not s.published and not (s.publish_consent or {}).get(role):
            out.append("publish")
        if role == "team" and s.prediction_withheld and s.custody == "team":
            out.append("open_prediction")
        return out
    out = list((team if role == "team" else lab).get(s.state, []))
    if role == "team" and s.state == "prediction_sealed" and not s.past_lab_ids:
        out.append("seal_prediction")
    return out


def to_dict(s: BvStudy, viewer_id: str | None, names: dict[str, str] | None = None) -> dict[str, Any]:
    role = role_of(s, viewer_id) if viewer_id else None
    invited = aware(s.invited_at)
    out = {
        "id": s.id, "title": s.title, "field": s.field, "state": s.state, "team_id": s.team_id, "lab_id": s.lab_id,
        "team_name": (names or {}).get(s.team_id), "lab_name": (names or {}).get(s.lab_id or ""),
        "price_minor": s.price_minor, "currency": s.currency, "deal_id": s.deal_id, "funded_at": iso(s.funded_at),
        "payment_state": s.payment_state, "custody": s.custody, "prediction_sealed_at": iso(s.prediction_sealed_at),
        "prediction_seal_id": s.prediction_seal_id, "protocol_seal_id": s.protocol_seal_id,
        "protocol_sha256": s.protocol_sha256, "protocol_version": s.protocol_version,
        "change_request": s.change_request, "result_deadline": iso(s.result_deadline), "result_at": iso(s.result_at),
        "invite_expires_at": iso(invited + timedelta(days=INVITE_DAYS)) if invited and s.state == "lab_invited" else None,
        "open_by": iso(s.open_by) if s.state == "result_in" else None, "result_seal_id": s.result_seal_id,
        "outcome_seal_id": s.outcome_seal_id, "opened_at": iso(s.opened_at),
        "prediction_withheld": s.prediction_withheld, "readings": s.readings or {},
        "publish_consent": s.publish_consent or {}, "publish_at": None if s.published else iso(s.publish_at),
        "published": s.published, "published_at": iso(s.published_at), "ended_at": iso(s.ended_at),
        "ended_note": s.ended_note, "created_at": iso(s.created_at), "your_role": role,
        "waiting_on": waiting_on(s), "actions": actions(s, role) if role else [],
        "payment_rule": PAYMENT_RULE if s.price_minor else UNPAID_RULE, "publish_rule": PUBLISH_RULE,
    }
    if role == "lab" and s.state != "opened":
        # nothing about the sealed prediction beyond "it is sealed, since then"
        out["prediction_seal_id"] = None
    if role == "lab" and s.state == "lab_accepted" and s.protocol_seal_id:
        out["protocol_sha256"] = None  # superseded: the lab asked for changes to it
    return out


def detail(db: Session, s: BvStudy, viewer_id: str) -> dict[str, Any]:
    from .people import names

    return to_dict(s, viewer_id, names(db, s, viewer_id))


def my_studies(db: Session, user_id: str) -> list[dict[str, Any]]:
    from agora.modules.profile import api as profile

    rows = db.execute(select(BvStudy).where(or_(BvStudy.team_id == user_id, BvStudy.lab_id == user_id))
                      .order_by(BvStudy.updated_at.desc(), BvStudy.id).limit(LIST_LIMIT)).scalars().all()
    ids = {i for s in rows for i in (s.team_id, s.lab_id) if i and i != "deleted"}
    names = profile.visible_names(db, ids, user_id) if ids else {}
    out = [to_dict(s, user_id, names) for s in rows]
    # my turn first, then what the other side is doing, then what is over
    return sorted(out, key=lambda d: 0 if d["waiting_on"] == d["your_role"] else
                  2 if d["state"] in ENDED or d["published"] else 1)


def options() -> dict[str, Any]:
    return {"paid_available": paid_available(), "currencies": list(CURRENCIES), "payment_rule": PAYMENT_RULE,
            "unpaid_rule": UNPAID_RULE, "publish_rule": PUBLISH_RULE, "invite_days": INVITE_DAYS,
            "open_days": OPEN_DAYS, "publish_days": PUBLISH_DAYS, "default_result_days": DEFAULT_RESULT_DAYS,
            "max_result_days": MAX_RESULT_DAYS}


def _public(s: BvStudy, names: dict[str, str]) -> dict[str, Any]:
    """What a published outcome shows everyone signed in: no price, payment or seal details."""
    return {"id": s.id, "title": s.title, "field": s.field, "published": True, "published_at": iso(s.published_at),
            "opened_at": iso(s.opened_at), "prediction_sealed_at": iso(s.prediction_sealed_at),
            "team_name": names.get(s.team_id), "lab_name": names.get(s.lab_id or ""),
            "paid": bool(s.price_minor), "prediction_withheld": s.prediction_withheld, "readings": s.readings or {},
            "protocol_sha256": s.protocol_sha256}


def public_list(db: Session, viewer_id: str, before: str | None = None) -> dict[str, Any]:
    from agora.modules.profile import api as profile

    q = select(BvStudy).where(BvStudy.published.is_(True))
    if before:
        at = db.execute(select(BvStudy.published_at).where(BvStudy.id == before)).scalar_one_or_none()
        if at is not None:
            q = q.where(or_(BvStudy.published_at < at, (BvStudy.published_at == at) & (BvStudy.id < before)))
    rows = list(db.execute(q.order_by(BvStudy.published_at.desc(), BvStudy.id.desc()).limit(PAGE + 1)).scalars())
    more, rows = len(rows) > PAGE, rows[:PAGE]
    ids = {i for s in rows for i in (s.team_id, s.lab_id) if i and i != "deleted"}
    names = profile.visible_names(db, ids, viewer_id) if ids else {}
    return {"items": [_public(s, names) for s in rows], "next_before": rows[-1].id if more else None}


def public_record(db: Session, study_id: str, viewer_id: str | None = None) -> dict:
    from .common import seal_api
    from .people import names

    s = db.get(BvStudy, study_id)
    if s is None or not s.published:
        raise NotFound("not published")
    import base64

    raw = seal_api().owner_payload(db, s.protocol_seal_id, s.team_id) if s.protocol_seal_id else None
    return {**_public(s, names(db, s, viewer_id) if viewer_id else {}), **_payloads(db, s),
            "protocol_b64": base64.b64encode(raw).decode() if raw else None}


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    """Every study the member is part of, with their own sealed contents (and, once opened, both sides')."""
    import base64

    from .common import seal_api

    out = []
    for s in db.execute(select(BvStudy).where(or_(BvStudy.team_id == user_id, BvStudy.lab_id == user_id))).scalars():
        mine = {}
        for key, sid in (("prediction", s.prediction_seal_id), ("protocol", s.protocol_seal_id), ("result", s.result_seal_id)):
            raw = seal_api().owner_payload(db, sid, user_id) if sid else None
            if raw is not None:
                mine[f"{key}_b64"] = base64.b64encode(raw).decode()
        d = to_dict(s, user_id)
        d.pop("actions")
        out.append({**d, "my_contents": mine, **({"opened": _payloads(db, s)} if s.state == "opened" else {})})
    return {"studies": out}


def study_status(db: Session, study_id: str) -> dict:
    return to_dict(get_study(db, study_id), None)

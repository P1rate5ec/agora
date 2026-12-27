"""Building, withdrawing and checking passports; the owner's overview; export and erasure."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.ids import utcnow

from . import allowance, approvals, identity, page, signing
from .approvals import aware
from .models import Allowance, PassportPrefs, PassportTest, SpendRecord, StandingTerms
from .upsert import get_or_create

VALID_HOURS = 24
MAX_TESTS_SHOWN = 50
FAILED = ("fail", "failed")
CLOCK_SKEW = timedelta(minutes=5)


def record_test(db: Session, agent_id: str, test_kind: str, name: str, result: str, evidence_ref: str = "", agent_version: str = "") -> str:
    if identity.resolve(db, agent_id) is None:
        raise NotFound("agent not found")
    line = identity.clean_name  # strangers see these: no hidden or direction characters
    row = PassportTest(agent_id=agent_id, test_kind=line(test_kind, 48), name=line(name, 200), result=line(result, 64),
                       evidence_ref=line(evidence_ref, 300), agent_version=line(agent_version, 64))
    db.add(row)
    db.flush()
    return row.id


# ---------------------------------------------------------------- what the owner decides

def _prefs(db: Session, agent_id: str) -> PassportPrefs | None:
    return db.execute(select(PassportPrefs).where(PassportPrefs.agent_id == agent_id)).scalar_one_or_none()


def _prefs_for_change(db: Session, owner_id: str, agent_id: str) -> PassportPrefs:
    identity.owned(db, owner_id, agent_id)
    row = get_or_create(db, PassportPrefs, {"agent_id": agent_id}, {"owner_id": owner_id})
    row.owner_id = owner_id
    return row


def set_owner_display(db: Session, owner_id: str, agent_id: str, owner_display: str) -> PassportPrefs:
    identity.owned(db, owner_id, agent_id)
    if owner_display not in ("name", "pen_name"):
        raise BadRequest("owner_display must be name or pen_name")
    if owner_display == "pen_name" and identity.pen_name_of(db, owner_id) is None:
        raise BadRequest("set up a pen name on your profile first")
    row = _prefs_for_change(db, owner_id, agent_id)
    if (row.owner_display or "name") != owner_display:
        row.valid_from = utcnow()  # copies that show the other name stop counting
    row.owner_display = owner_display
    db.flush()
    return row


def withdraw(db: Session, owner_id: str, agent_id: str) -> dict[str, Any]:
    """Take the passport back: the public page is gone and every copy anyone kept fails the check, at once."""
    row = _prefs_for_change(db, owner_id, agent_id)
    if row.withdrawn_at is None:
        row.withdrawn_at = utcnow()
        db.flush()
    return preview(db, owner_id, agent_id)


def share_again(db: Session, owner_id: str, agent_id: str) -> dict[str, Any]:
    if identity.owned(db, owner_id, agent_id)["status"] != "active":
        raise Conflict("this agent has been stopped")
    row = _prefs_for_change(db, owner_id, agent_id)
    if row.withdrawn_at is not None:
        row.withdrawn_at, row.valid_from = None, utcnow()  # the withdrawn copies stay dead
        db.flush()
    return preview(db, owner_id, agent_id)


def _state(info: dict[str, Any], prefs: PassportPrefs | None) -> str:
    return "withdrawn" if prefs is not None and prefs.withdrawn_at is not None else "stopped" if info["status"] != "active" else "shared"


def preview(db: Session, owner_id: str, agent_id: str) -> dict[str, Any]:
    """Owner only: the document a stranger would see (unsigned, so a preview is never mistaken for a passport)."""
    info = identity.owned(db, owner_id, agent_id)
    prefs = _prefs(db, agent_id)
    doc = _document(db, info, prefs)
    return {"state": _state(info, prefs), "owner_display": prefs.owner_display if prefs else "name",
            "passport": doc, "can": [page.scope_text(s) for s in doc["permissions"]["scopes"]], "groups": owner_groups(db, owner_id, agent_id)}


# ---------------------------------------------------------------- the document

def build_passport(db: Session, agent_id: str, *, sign: bool = True) -> dict[str, Any]:
    """The public passport. No such agent, a withdrawn passport and a deleted owner are the same 404."""
    info = identity.resolve(db, agent_id)
    prefs = _prefs(db, agent_id) if info else None
    if info is None or info["owner_status"] == "deleted" or (prefs is not None and prefs.withdrawn_at is not None):
        raise NotFound("agent not found")
    doc = _document(db, info, prefs)
    if sign:
        doc["signature"] = signing.sign(doc)
    return doc


def _document(db: Session, info: dict[str, Any], prefs: PassportPrefs | None) -> dict[str, Any]:
    agent_id = info["agent_id"]
    scopes, n_groups = identity.scopes_and_groups(db, info)
    tests = db.execute(select(PassportTest).where(PassportTest.agent_id == agent_id)
                       .order_by(PassportTest.created_at.desc(), PassportTest.id).limit(MAX_TESTS_SHOWN)).scalars().all()
    shown = [{"kind": t.test_kind, "name": t.name, "result": t.result, "evidence_ref": t.evidence_ref,
              "agent_version": t.agent_version, "at": (aware(t.created_at) or t.created_at).isoformat()} for t in tests]
    owner = identity.owner_label(db, info["owner_id"], prefs.owner_display if prefs else "name")
    now = utcnow()
    return {
        "passport_version": 1, "issuer": "agora", "agent_id": agent_id, "name": identity.public_agent_name(db, info, owner),
        "is_ai": True, "kind": info["kind"], "status": info["status"], "created_at": _iso(info["created_at"]), "owner": owner,
        "permissions": {"scopes": scopes, "groups_may_post_count": n_groups,
                        "never": ["send or accept connect requests on its own", "change its own permissions or limits",
                                  "agree to spend above its owner's limit without its owner's approval"]},
        "tests_passed": [t for t in shown if t["result"].strip().lower() not in FAILED],
        "tests_failed": [t for t in shown if t["result"].strip().lower() in FAILED],
        "track_record": identity.track_record(db, info),
        "revocations": {"agent_revoked": info["status"] == "revoked", "agent_revoked_at": _iso(info["revoked_at"]),
                        "tokens_revoked": identity.revoked_tokens(db, info)},
        "issued_at": now.isoformat(), "valid_until": (now + timedelta(hours=VALID_HOURS)).isoformat(),
        "notice": "Summary computed by Agora from its own logs. It is not a guarantee of quality and not legal advice.",
    }


def _iso(d: datetime | None) -> str | None:
    d = aware(d)
    return d.isoformat() if d else None


def owner_groups(db: Session, owner_id: str, agent_id: str) -> list[dict[str, str]]:
    """Owner-only: the groups the passport counts (names are not shown publicly)."""
    info = identity.owned(db, owner_id, agent_id)
    return [{"group_id": g.id, "name": g.name} for g in identity.postable_groups(db, info)] if info["status"] == "active" else []


# ---------------------------------------------------------------- checking a copy

VERDICTS = {
    "valid": "This passport is real and still counts.",
    "not_a_passport": "This is not an Agora passport.",
    "altered": "This passport was changed after Agora signed it. Do not trust it.",
    "unknown_key": "This passport was not signed with a key Agora uses. Do not trust it.",
    "withdrawn": "This copy no longer counts: the owner took it back or replaced it.",
    "stopped": "This passport is real, but the agent has been stopped since.",
    "expired": "This copy is real but too old. Ask for a new one.",
}
NOT_CHECKED = {"malformed": "not_a_passport", "bad_signature": "altered", "unknown_key": "unknown_key"}


def _time(value: Any) -> datetime | None:
    try:
        return aware(datetime.fromisoformat(value))
    except (TypeError, ValueError):
        return None


def verify(db: Session, doc: dict[str, Any]) -> dict[str, Any]:
    """The verdict on a passport somebody was given. Nothing from the document is repeated as fact unless the
    signature holds. `changed` names what is different on the agent's passport now."""
    sig = signing.check(doc)
    if sig != "ok":
        return _verdict(NOT_CHECKED[sig])
    issued, until = _time(doc.get("issued_at")), _time(doc.get("valid_until"))
    agent_id = doc.get("agent_id")
    if doc.get("issuer") != "agora" or doc.get("passport_version") != 1 or not isinstance(agent_id, str) or not issued or not until:
        return _verdict("not_a_passport")
    now, info, prefs = utcnow(), identity.resolve(db, agent_id), _prefs(db, agent_id)
    verdict, changed = "valid", []
    if info is None or info["owner_status"] == "deleted" or (prefs is not None and (
            prefs.withdrawn_at is not None or (prefs.valid_from is not None and issued < (aware(prefs.valid_from) or issued)))):
        verdict = "withdrawn"
    elif info["status"] != "active":
        verdict = "stopped"
    elif now >= until or issued > now + CLOCK_SKEW:
        verdict = "expired"
    else:
        current = _document(db, info, prefs)
        changed = [k for k in ("name", "owner", "permissions", "tests_passed", "tests_failed") if doc.get(k) != current[k]]
        if (doc.get("track_record") or {}).get("reports_upheld") != current["track_record"]["reports_upheld"]:
            changed.append("reports_upheld")
    signature = doc["signature"]
    return {**_verdict(verdict), "signature_ok": True, "changed": changed, "test_key": signing.is_test_key(signature),
            "card": {"agent_id": agent_id, "name": doc.get("name"), "owner": doc.get("owner"),
                     "issued_at": doc["issued_at"], "valid_until": doc["valid_until"]}}


def _verdict(code: str) -> dict[str, Any]:
    return {"valid": code == "valid", "verdict": code, "message": VERDICTS[code], "signature_ok": False, "changed": [],
            "test_key": False, "card": None}


# ---------------------------------------------------------------- the owner's overview

def overview(db: Session, owner_id: str) -> dict[str, Any]:
    from agora.core.config import get_settings

    agents = identity.agents_of(db, owner_id)
    ids = [i["agent_id"] for i in agents]
    prefs = {p.agent_id: p for p in db.execute(select(PassportPrefs).where(PassportPrefs.agent_id.in_(ids))).scalars()}
    limits = {a.agent_id: a for a in db.execute(select(Allowance).where(Allowance.agent_id.in_(ids), Allowance.owner_id == owner_id)).scalars()}
    waiting = approvals.waiting_counts(db, owner_id)
    pen = identity.pen_name_of(db, owner_id)
    base = get_settings().public_base_url.rstrip("/")
    return {"pen_name": pen["pen_name"] if pen else None, "agents": [
        {"agent_id": i["agent_id"], "name": i["name"], "kind": "outside" if i["kind"] == "byoagent" else "agora", "status": i["status"],
         "passport_state": _state(i, prefs.get(i["agent_id"])), "created_at": i["created_at"],
         "owner_display": prefs[i["agent_id"]].owner_display if i["agent_id"] in prefs else "name",
         "share_url": f"{base}/v1/passport/{i['agent_id']}?format=html", "approvals_waiting": waiting.get(i["agent_id"], 0),
         "allowance": allowance.describe(db, owner_id, limits[i["agent_id"]]) if i["agent_id"] in limits else None} for i in agents]}


# ---------------------------------------------------------------- lifecycle and data rights

def agent_stopped(db: Session, agent_id: str) -> None:
    """A stopped agent never comes back: switch its allowance and its card of terms off (both checks also refuse it)."""
    db.execute(update(Allowance).where(Allowance.agent_id == agent_id).values(enabled=False).execution_options(synchronize_session="fetch"))
    db.execute(update(StandingTerms).where(StandingTerms.subject_kind == "agent", StandingTerms.subject_id == agent_id)
               .values(enabled=False).execution_options(synchronize_session="fetch"))


def erase_user(db: Session, user_id: str) -> None:
    """Account deletion: everything about the member and their agents, and the member's id in other people's rows."""
    agent_ids = {i["agent_id"] for i in identity.agents_of(db, user_id, limit=100_000)}
    for model in (Allowance, PassportPrefs, SpendRecord):
        agent_ids |= set(db.execute(select(model.agent_id).where(model.owner_id == user_id)).scalars())
    for model in (Allowance, PassportPrefs, SpendRecord):
        db.execute(delete(model).where(or_(model.owner_id == user_id, model.agent_id.in_(agent_ids))))
    db.execute(delete(PassportTest).where(PassportTest.agent_id.in_(agent_ids)))
    db.execute(delete(StandingTerms).where(or_((StandingTerms.subject_kind == "user") & (StandingTerms.subject_id == user_id),
                                               (StandingTerms.subject_kind == "agent") & StandingTerms.subject_id.in_(agent_ids))))
    db.execute(update(StandingTerms).where(StandingTerms.published_by == user_id).values(published_by=""))
    db.execute(update(SpendRecord).where(SpendRecord.counterparty_id == user_id).values(counterparty_id=""))
    for row in db.execute(select(Allowance).where(Allowance.counterparties.is_not(None)).execution_options(yield_per=500)).scalars():
        if user_id in (row.counterparties or []):
            row.counterparties = [c for c in row.counterparties or [] if c != user_id]  # may become []: nobody, never "anyone"
    db.flush()


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    def mine(model: Any, *where: Any) -> list[Any]:
        return list(db.execute(select(model).where(*where)).scalars())

    agent_ids = [i["agent_id"] for i in identity.agents_of(db, user_id, limit=100_000)]
    return {
        "allowances": [{"agent_id": a.agent_id, "currency": a.currency, "per_tx_minor": a.per_tx_minor, "per_day_minor": a.per_day_minor,
                        "per_month_minor": a.per_month_minor, "purposes": a.purposes, "counterparties": a.counterparties,
                        "enabled": a.enabled} for a in mine(Allowance, Allowance.owner_id == user_id)],
        "standing_terms": [{"kind": t.subject_kind, "subject_id": t.subject_id, "offers": t.offers, "enabled": t.enabled,
                            "updated_at": _iso(t.updated_at)} for t in mine(StandingTerms, StandingTerms.published_by == user_id)],
        "passport_settings": [{"agent_id": p.agent_id, "owner_display": p.owner_display, "withdrawn_at": _iso(p.withdrawn_at)}
                              for p in mine(PassportPrefs, PassportPrefs.owner_id == user_id)],
        "agent_payments": [{"agent_id": s.agent_id, "amount_minor": s.amount_minor, "currency": s.currency, "purpose": s.purpose,
                            "counterparty_id": s.counterparty_id, "approved_by_you": s.approval_id is not None, "released": s.released,
                            "at": _iso(s.created_at)} for s in mine(SpendRecord, SpendRecord.owner_id == user_id)],
        "agent_tests": [{"agent_id": t.agent_id, "kind": t.test_kind, "name": t.name, "result": t.result, "agent_version": t.agent_version,
                         "at": _iso(t.created_at)} for t in mine(PassportTest, PassportTest.agent_id.in_(agent_ids))],
    }

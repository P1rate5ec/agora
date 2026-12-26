"""The result with its evidence, each side's answer to it, short responses, and the optional public page."""
from __future__ import annotations

from datetime import timedelta
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.ids import utcnow

from . import common as c
from .models import SIDispute, SIResponse, SIResult


def safe_url(url: str) -> str:
    """An ordinary web address (no scripts, no logins in the address, no spaces), or 400."""
    url = url.strip()
    if not url:
        return ""
    try:
        parts = urlsplit(url)
        ok = (parts.scheme in ("http", "https") and bool(parts.hostname) and not parts.username and not parts.password
              and not any(ch.isspace() or ord(ch) < 32 for ch in url))
    except ValueError:
        ok = False
    if not ok:
        raise BadRequest("the evidence link must be a plain http or https address")
    return url


def submit(db: Session, d: SIDispute, user_id: str, outcome: str, observations: str, data_sha256: str | None,
           evidence_url: str = "") -> SIResult:
    if user_id != d.lab_user_id or d.status != "running":
        raise NotFound("dispute not found")
    t = c.test_of(db, d.id, d.sealed_version or 0)
    if t is None or outcome not in t.success_criteria:
        raise BadRequest(f"outcome must be one of {sorted((t.success_criteria if t else {}).keys())}")
    observations, evidence_url = observations.strip(), safe_url(evidence_url)
    if not (observations or evidence_url or data_sha256):
        raise BadRequest("record what you saw: notes, a link to the data, or the data file's fingerprint")
    c.check_text(observations)
    body = {"dispute_id": d.id, "outcome": outcome, "observations": observations, "data_sha256": data_sha256,
            "evidence_url": evidence_url, "seal": d.seal_sha256}
    digest = c.sha(body)
    try:
        from agora.modules.seal import api as seal_api

        seal_id = seal_api.seal_hash(db, user_id, digest, "settleit_result", {"dispute_id": d.id})["seal_id"]
    except Exception:  # noqa: BLE001 - seal module off
        seal_id = None
    mine = {c.slot(d, user_id): {"verdict": "acknowledged", "reason": ""}} if c.is_party(d, user_id) else {}
    r = SIResult(dispute_id=d.id, lab_user_id=user_id, outcome=outcome, observations=observations,
                 data_sha256=data_sha256, evidence_url=evidence_url, sha256=digest, seal_id=seal_id, answers=mine,
                 answer_by=utcnow() + timedelta(days=c.ANSWER_DAYS))
    db.add(r)
    d.status, d.deadline_at, d.cancel_requested_by = "resulted", None, None
    db.flush()
    for uid in c.parties(d):
        if uid != user_id:
            c.tell(db, d, uid, "settleit.result", "The result is in: acknowledge or contest it")
    events.publish(db, "settleit.resulted", {"dispute_id": d.id, "outcome": outcome})
    return r


def standing(d: SIDispute, r: SIResult) -> str:
    """contested | acknowledged | no_answer | waiting. Silence is never treated as agreement."""
    verdicts = [a.get("verdict") for a in (r.answers or {}).values()]
    if "contested" in verdicts:
        return "contested"
    if verdicts.count("acknowledged") == 2:
        return "acknowledged"
    if r.answer_by and c.aware(r.answer_by) <= utcnow():
        return "no_answer"
    return "waiting"


def answer(db: Session, d: SIDispute, user_id: str, verdict: str, reason: str = "") -> SIResult:
    c.require_party(d, user_id)
    c.expect(d, "resulted", msg="there is no result to answer yet")
    r = c.result_of(db, d.id)
    assert r is not None
    if r.answer_by and c.aware(r.answer_by) <= utcnow():
        raise Conflict("the time to answer this result has passed")
    reason = reason.strip() if verdict == "contested" else ""
    if verdict == "contested" and len(reason) < 3:
        raise BadRequest("say why you contest it")
    c.check_text(reason)
    new = {"verdict": verdict, "reason": reason}
    if (r.answers or {}).get(c.slot(d, user_id)) != new:
        r.answers = {**(r.answers or {}), c.slot(d, user_id): new}
        d.publish_consent = []  # consent was given to the record as it stood
        db.flush()
        c.tell(db, d, c.other(d, user_id), "settleit.result_answer",
               "The other side contested the result" if verdict == "contested" else "The other side acknowledged the result")
    return r


def respond(db: Session, d: SIDispute, user_id: str, text: str) -> SIResponse:
    c.require_party(d, user_id)
    c.expect(d, "resulted", msg="responses open once the result is in")
    c.require_live(db, d)
    if db.execute(select(SIResponse).where(SIResponse.dispute_id == d.id, SIResponse.user_id == user_id)).scalar_one_or_none():
        raise Conflict("you already added your response")
    text = text.strip()
    if not text:
        raise BadRequest("the response is empty")
    c.check_text(text)
    r = SIResponse(dispute_id=d.id, user_id=user_id, text=text)
    db.add(r)
    d.publish_consent = []
    db.flush()
    c.tell(db, d, c.other(d, user_id), "settleit.response", "The other side added a response")
    return r


def consent_publish(db: Session, d: SIDispute, user_id: str, on: bool) -> SIDispute:
    c.require_party(d, user_id)
    if not c.publish_flag():
        raise NotFound("feature not enabled")
    if on:
        if d.publish_blocked:
            raise Conflict("Agora staff took this record down, so it cannot be published again")
        c.expect(d, "resulted", msg="you can agree to publish once the result is in")
        c.require_live(db, d)
    have = set(d.publish_consent)
    have.add(user_id) if on else have.discard(user_id)
    d.publish_consent = sorted(have)
    db.flush()
    return d


def published(db: Session, did: str, viewer_id: str) -> SIDispute:
    d = db.get(SIDispute, did)
    if (not c.publish_flag() or d is None or d.status != "resulted" or d.publish_blocked or not set(d.publish_consent) >= set(c.parties(d))
            or any(c.blocked(db, viewer_id, u) for u in c.parties(d))):
        raise NotFound("not found")
    return d


def report(db: Session, did: str, user_id: str, details: str) -> None:
    """Send this to Agora's moderators: anyone who can see it, as one of the people in it or as a reader."""
    from agora.modules.moderation import api as mod

    d = db.get(SIDispute, did)
    if d is None or not c.can_see(d, user_id):
        d = published(db, did, user_id)
    if not mod.allow_action(db, user_id, f"settleit.rep.{d.id[:40]}", 1, 86400):
        return  # already sent today; the answer is the same
    mod.report(db, user_id, "other", f"settleit:{d.id}", "other",
               f"Settle It: {d.topic}\n{details.strip()[:500]}")
    d.reports += 1
    db.flush()


def reported(db: Session, limit: int = 100) -> list[dict]:
    """For staff: published records somebody reported. Unpublished ones stay between the people in them."""
    rows = db.scalars(select(SIDispute).where(SIDispute.reports > 0, SIDispute.status == "resulted",
                                              SIDispute.publish_blocked.is_(False))
                      .order_by(SIDispute.reports.desc(), SIDispute.id))
    out = []
    for d in rows:
        if not set(d.publish_consent) >= set(c.parties(d)):
            continue
        words = [t for u in c.parties(d) if (x := c.claim_of(db, d.id, u)) for t in (x.claim, x.prediction, x.would_change_mind)]
        out.append({"id": d.id, "topic": d.topic, "reports": d.reports, "words": [w for w in words if w]})
        if len(out) >= limit:
            break
    return out


def take_down(db: Session, did: str) -> SIDispute:
    d = db.execute(select(SIDispute).where(SIDispute.id == did).with_for_update()).scalar_one_or_none()
    if d is None or d.status != "resulted" or not d.publish_consent:
        raise NotFound("published record not found")
    d.publish_blocked, d.publish_consent = True, []
    db.flush()
    for uid in c.parties(d):
        c.tell(db, d, uid, "settleit.unpublished", "Agora staff took down your published record; you both still have it")
    return d


def keep_up(db: Session, did: str) -> SIDispute:
    d = db.get(SIDispute, did)
    if d is None or not d.reports:
        raise NotFound("published record not found")
    d.reports = 0
    db.flush()
    return d

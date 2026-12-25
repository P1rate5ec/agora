"""Grant Shelf: the lender's side (applications and their encrypted parts) and the search. Never decrypts: texts
arrive encrypted from the lender's client. Loans are in loans.py."""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, defer

from agora.core.errors import BadRequest, NotFound
from agora.core.ids import utcnow
from agora.core.release_gate import FeatureUnavailable
from agora.fieldlimits import BLOB

from .models import GrantApplication, GrantDoc

PARTS = ("full_text", "aims_page", "reviewer_summary")
SCOPES = ("everyone", "connections", "field", "career_stage")
MAX_APPLICATIONS = 100  # active, per lender
COMMIT_V2 = "hmac-sha256-salted/v2"
SEARCH_SCAN = 400
SEARCH_PAGE = 50

REDACTION_CHECKLIST = [
    "Remove or black out personal data: names of staff, students and referees you are not entitled to share, emails, phone numbers.",
    "Remove salaries, personal budget lines and any employment or immigration details.",
    "Remove confidential partner, industry or unpublished third-party data you do not own.",
    "Check the funder's terms: some funders treat applications and reviews as confidential. You are responsible for lending only what you may.",
    "Remove reviewer names or anything that identifies a reviewer.",
    "Do not lend text you do not want copied: borrowers agree not to reuse it, but a screenshot cannot be prevented.",
]
TERMS = [
    "Use this application only to learn how a successful or unsuccessful application was written.",
    "Do not redistribute, copy, photograph or share it in any form.",
    "Do not reuse its text, figures or ideas in your own submissions.",
    "Access expires and can be revoked at any time; it is logged and watermarked with your loan id.",
]
NOTICE = ("Agora does not provide legal advice. Whether you may lend a document depends on the funder's confidentiality "
          "terms and your institution's rules. View-only and the watermark discourage copying; they cannot prevent it.")


def aware(dt: datetime | None) -> datetime | None:
    return dt if dt is None or dt.tzinfo else dt.replace(tzinfo=UTC)


def lazy(mod: str) -> Any | None:
    """Another module's api, or None when it is missing."""
    try:
        return __import__(f"agora.modules.{mod}", fromlist=["api"]).api
    except ImportError:
        return None


def vault() -> Any:
    api = lazy("vault")
    if api is None:
        raise FeatureUnavailable("vault")
    return api


def may_reach(db: Session, a: str, b: str) -> bool:
    """The shared contact rule, checked when asking, approving and at every opening. Fails closed."""
    mod = lazy("moderation")
    return bool(mod) and not mod.is_blocked(db, a, b) and bool(mod.may_reach(db, a, b))


def connected(db: Session, a: str, b: str) -> bool:
    req = lazy("requests")
    return bool(req and req.are_connected(db, a, b))


# ---------- applications ----------

def lender_count(db: Session, lender_id: str) -> int:
    return len(db.execute(select(GrantApplication.id).where(GrantApplication.lender_id == lender_id,
                                                            GrantApplication.status == "active")).all())


def check_year(year: int) -> None:
    if year > utcnow().year + 1:
        raise ValueError("the year is in the future")


def check_audience(a: dict) -> dict:
    """Keep only what the chosen scope uses; a scope without its list would silently show the application to nobody."""
    scope = a.get("scope", "everyone")
    if scope not in SCOPES:
        raise ValueError(f"audience.scope must be one of {', '.join(SCOPES)}")
    if scope == "field":
        return {"scope": scope, "fields": a.get("fields") or []}
    if scope == "career_stage":
        if not a.get("career_stages"):
            raise ValueError("choose at least one career stage")
        return {"scope": scope, "career_stages": a["career_stages"]}
    return {"scope": scope}


def check_public_text(*texts: str | None) -> None:
    """Funder, scheme, field and score band are read by strangers in the search, messages by the other side."""
    mod = lazy("moderation")
    for t in texts:
        if t and mod is not None and not mod.check_text(t)[0]:
            raise BadRequest("please rephrase: this text is not allowed here")


def create_application(db: Session, lender_id: str, d: dict) -> GrantApplication:
    check_year(d["year"])
    audience = check_audience(d.get("audience") or {})
    check_public_text(d["funder"], d["scheme"], d["field"], d.get("score_band"))
    if lender_count(db, lender_id) >= MAX_APPLICATIONS:
        raise ValueError("your shelf is full: withdraw an application first")
    app = GrantApplication(lender_id=lender_id, funder=d["funder"], scheme=d["scheme"], year=d["year"], field=d["field"],
                           outcome=d["outcome"], score_band=d.get("score_band") or None, audience=audience,
                           show_lender=d.get("show_lender") or "anonymous")
    db.add(app)
    db.flush()
    return app


def update_application(db: Session, app: GrantApplication, d: dict) -> GrantApplication:
    if d.get("audience") is not None:
        app.audience = check_audience(d["audience"])
    if d.get("show_lender") is not None:
        app.show_lender = d["show_lender"]
    if "score_band" in d:
        check_public_text(d["score_band"])
        app.score_band = d["score_band"] or None
    db.flush()
    return app


def lock_application(db: Session, app_id: str) -> GrantApplication | None:
    """Uploads, requests and approvals for one application run one after another."""
    return db.execute(select(GrantApplication).where(GrantApplication.id == app_id).with_for_update()
                      .execution_options(populate_existing=True)).scalar_one_or_none()


def get_doc(db: Session, app_id: str, part: str, content: bool = False) -> GrantDoc | None:
    q = select(GrantDoc).where(GrantDoc.application_id == app_id, GrantDoc.part == part)
    return db.execute(q if content else q.options(defer(GrantDoc.ciphertext))).scalar_one_or_none()


def put_doc(db: Session, app: GrantApplication, part: str, d: dict) -> GrantDoc:
    from . import loans

    if part not in PARTS:
        raise ValueError(f"part must be one of {', '.join(PARTS)}")
    if not d.get("redaction_confirmed"):
        raise ValueError("confirm the redaction checklist before uploading")
    if d.get("commit_alg", COMMIT_V2) != COMMIT_V2:
        raise ValueError(f"commit_alg must be {COMMIT_V2}")
    v = vault()
    sha = v.check_sealed_content(d["ciphertext"], d["nonce"], d["owner_wrapped_key"], d["sha256"],
                                 d.get("encrypted_meta"), BLOB)
    doc = get_doc(db, app.id, part)
    if doc is None:
        doc = GrantDoc(application_id=app.id, part=part)
        db.add(doc)
    elif doc.sha256 != sha:  # a new version has a new key: copies lent before can no longer be opened
        loans.end_for_part(db, app.id, part)
    doc.ciphertext, doc.nonce, doc.owner_wrapped_key = d["ciphertext"], d["nonce"], d["owner_wrapped_key"]
    doc.sha256, doc.commit_alg, doc.encrypted_meta = sha, COMMIT_V2, d["encrypted_meta"]
    doc.redaction_confirmed_at = utcnow()
    # no application id in the seal: the seal outlives a withdrawn application
    doc.seal_id = v.seal_commitment(db, app.lender_id, sha, "grantshelf_doc", {"part": part, "commit_alg": COMMIT_V2})
    db.flush()
    return doc


def remove_doc(db: Session, app: GrantApplication, part: str) -> None:
    from . import loans

    doc = get_doc(db, app.id, part)
    if doc is None:
        raise NotFound("document not found")
    loans.end_for_part(db, app.id, part, requests_too=True)
    db.delete(doc)
    db.flush()


def withdraw(db: Session, a: GrantApplication, tell: bool = True) -> None:
    from . import loans

    a.status = "withdrawn"
    for part in PARTS:
        loans.end_for_part(db, a.id, part, requests_too=True, tell=tell)
    for d in db.execute(select(GrantDoc).options(defer(GrantDoc.ciphertext))
                        .where(GrantDoc.application_id == a.id)).scalars().all():
        db.delete(d)
    db.flush()


def parts_for(db: Session, app_ids: list[str]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    if app_ids:
        for aid, part in db.execute(select(GrantDoc.application_id, GrantDoc.part)
                                    .where(GrantDoc.application_id.in_(app_ids))):
            out.setdefault(aid, []).append(part)
    return {aid: sorted(ps, key=PARTS.index) for aid, ps in out.items()}


def app_meta(db: Session, a: GrantApplication, own: bool = False, offers: list[str] | None = None) -> dict:
    """What a viewer sees. Others never get the lender's id, nor whom the lender chose to show it to; the pen name
    only when the lender agreed to it for this application."""
    d = {"id": a.id, "funder": a.funder, "scheme": a.scheme, "year": a.year, "field": a.field, "outcome": a.outcome,
         "score_band": a.score_band, "offers": offers if offers is not None else parts_for(db, [a.id]).get(a.id, [])}
    if own:
        return {**d, "audience": a.audience, "show_lender": a.show_lender, "status": a.status}
    prof = lazy("profile")
    persona = prof.persona_for(db, a.lender_id) if prof and a.show_lender == "pen_name" else None
    return {**d, "lender": {"pen_name": persona["pen_name"], "badges": persona["badges"]} if persona else None}


# ---------- who may see it ----------

def _in_audience(a: GrantApplication, profile: dict, is_connected: bool) -> bool:
    aud = a.audience or {}
    scope = aud.get("scope", "everyone")
    if scope == "connections":
        return is_connected
    if scope == "field":
        wanted = {f.lower() for f in (aud.get("fields") or [a.field])}
        return bool(wanted & {str(f).lower() for f in profile.get("fields") or []})
    if scope == "career_stage":
        return profile.get("career_stage") in (aud.get("career_stages") or [])
    return scope == "everyone"


def borrower_profile(db: Session, user_id: str) -> dict | None:
    """A borrower needs a profile."""
    prof = lazy("profile")
    return prof.get_profile(db, user_id) if prof else None


def eligible(db: Session, a: GrantApplication, borrower_id: str) -> bool:
    if a.status != "active" or a.lender_id == borrower_id or not may_reach(db, a.lender_id, borrower_id):
        return False
    profile = borrower_profile(db, borrower_id)
    return bool(profile) and _in_audience(a, profile, connected(db, a.lender_id, borrower_id))  # type: ignore[arg-type]


def search(db: Session, borrower_id: str, funder: str = "", scheme: str = "", field: str = "",
           year: int | None = None) -> list[dict]:
    profile = borrower_profile(db, borrower_id)
    if not profile:
        return []
    q = select(GrantApplication).where(GrantApplication.status == "active", GrantApplication.lender_id != borrower_id,
                                       GrantApplication.id.in_(select(GrantDoc.application_id)))
    for col, val in ((GrantApplication.funder, funder), (GrantApplication.scheme, scheme), (GrantApplication.field, field)):
        if val.strip():
            q = q.where(col.icontains(val.strip(), autoescape=True))
    if year:
        q = q.where(GrantApplication.year == year)
    reach: dict[str, bool] = {}
    linked: dict[str, bool] = {}
    found: list[GrantApplication] = []
    # ordered by facts anyone sees, never by when it was put on the shelf
    for a in db.execute(q.order_by(GrantApplication.year.desc(), GrantApplication.funder, GrantApplication.id)
                        .limit(SEARCH_SCAN)).scalars():
        needs_link = (a.audience or {}).get("scope") == "connections"
        if needs_link and a.lender_id not in linked:
            linked[a.lender_id] = connected(db, a.lender_id, borrower_id)
        if not _in_audience(a, profile, linked.get(a.lender_id, False)):
            continue
        if a.lender_id not in reach:
            reach[a.lender_id] = may_reach(db, a.lender_id, borrower_id)
        if reach[a.lender_id]:
            found.append(a)
            if len(found) == SEARCH_PAGE:
                break
    offers = parts_for(db, [a.id for a in found])
    return [app_meta(db, a, offers=offers.get(a.id, [])) for a in found]

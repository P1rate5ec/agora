from __future__ import annotations

import re
from typing import Any

import httpx
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.ids import utcnow
from agora.core.models import User

from . import settings
from .clients_more import SOURCES, get_client
from .models import IntegrationConnection, IntegrationWork

WORK_COLS = ("source", "external_id", "doi", "title", "abstract", "year", "topics", "coauthor_keys", "cited_by_count", "url")


class IntegrationError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status, self.detail = status, detail


def check_source(source: str) -> None:
    if source not in SOURCES:
        raise IntegrationError(404, f"unknown source {source}")


def get_connection(db: Session, user_id: str, source: str) -> IntegrationConnection | None:
    return db.execute(select(IntegrationConnection).where(
        IntegrationConnection.user_id == user_id, IntegrationConnection.source == source)).scalar_one_or_none()


def default_account(db: Session, user_id: str, source: str) -> str:
    user = db.get(User, user_id)
    if source in ("orcid", "openalex") and user and user.orcid:
        return user.orcid
    return ""


def connect(db: Session, user_id: str, source: str, consent: bool, account_id: str | None) -> IntegrationConnection:
    """Records explicit consent. Nothing is fetched until `sync`."""
    check_source(source)
    if not consent:
        raise IntegrationError(400, "explicit consent is required before connecting a source")
    account = (account_id or "").strip() or default_account(db, user_id, source)
    if source == "google_scholar":
        if not re.match(r"^https://scholar\.google\.[a-z.]+/citations\?", account):
            raise IntegrationError(422, "give your public Google Scholar profile URL (https://scholar.google.com/citations?user=...)")
    elif source != "crossref" and not account:
        raise IntegrationError(422, "account_id is required for this source")
    if len(account) > 500 or any(c in account for c in "\r\n\x00"):
        raise IntegrationError(422, "invalid account_id")
    unverified = source in VERIFIED_SOURCES and account != (verified_orcid(db, user_id) or "")
    if unverified:  # one unverified identity at a time: nobody proved the member owns it
        for other in db.execute(select(IntegrationConnection).where(
                IntegrationConnection.user_id == user_id, IntegrationConnection.unverified.is_(True))).scalars():
            if other.account_id != account:
                raise IntegrationError(409, "you can claim one unverified identity at a time; remove it first")
    conn = get_connection(db, user_id, source)
    if conn is None:
        conn = IntegrationConnection(user_id=user_id, source=source)
        db.add(conn)
    elif conn.account_id != account:
        # Another account on the same source: works from the old one must not stay mixed in (and be shown as
        # verified when the new account is the member's signed-in ORCID iD).
        db.execute(delete(IntegrationWork).where(IntegrationWork.user_id == user_id, IntegrationWork.source == source))
    if conn.account_id != account:
        conn.display_name = ""
    conn.account_id, conn.status, conn.consent_at, conn.last_error = account, "connected", utcnow(), ""
    if conn.id and bool(conn.unverified) != unverified:  # e.g. the member signed in with ORCID: upgrade existing works
        db.execute(update(IntegrationWork).where(IntegrationWork.user_id == user_id, IntegrationWork.source == source)
                   .values(unverified=unverified))
    conn.unverified = unverified
    db.flush()
    return conn


def sync(db: Session, user_id: str, source: str, secret: str = "", dois: list[str] | None = None) -> int:
    """Import works from the source. `secret` (Zotero key / GitHub token) is used for this call only, never stored."""
    check_source(source)
    conn = get_connection(db, user_id, source)
    if conn is None or conn.status not in ("connected", "error"):
        raise IntegrationError(409, "connect this source (and consent) before syncing")
    if source == "google_scholar":  # link only: no scraping, nothing to import
        conn.last_sync = utcnow()
        return 0
    kw: dict[str, Any] = {}
    if secret and source == "zotero":
        kw["api_key"] = secret
    elif secret and source == "github":
        kw["token"] = secret
    try:
        client = get_client(source, **kw)
        assert client is not None
    except settings.IntegrationsConfigError as exc:
        raise IntegrationError(503, "research imports are not configured on this server") from exc
    try:
        items = client.fetch_works(conn.account_id, dois=dois or [])
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        conn.status, conn.last_error = "error", type(exc).__name__
        db.flush()
        raise IntegrationError(502, f"{source} did not respond usefully") from exc
    existing = {w.external_id: w for w in db.execute(select(IntegrationWork).where(
        IntegrationWork.user_id == user_id, IntegrationWork.source == source)).scalars()}
    count = 0
    for it in items:
        ext = str(it.get("external_id") or it.get("doi") or "")[:300]
        if not ext or not it.get("title"):
            continue
        row = existing.get(ext)
        if row is None:
            row = IntegrationWork(user_id=user_id, source=source, external_id=ext)
            db.add(row)
            existing[ext] = row
        for col in WORK_COLS[2:] + ("references",):
            if col in it:
                setattr(row, col, it[col])
        row.unverified = bool(conn.unverified)
        count += 1
    conn.status, conn.last_error, conn.last_sync = "connected", "", utcnow()
    db.flush()
    events.publish(db, "integrations.synced", {"user_id": user_id, "source": source, "count": count})
    return count


def disconnect(db: Session, user_id: str, source: str) -> int:
    """Deletes the connection and every work imported from this source."""
    check_source(source)
    res = db.execute(delete(IntegrationWork).where(IntegrationWork.user_id == user_id, IntegrationWork.source == source))
    db.execute(delete(IntegrationConnection).where(
        IntegrationConnection.user_id == user_id, IntegrationConnection.source == source))
    db.flush()
    return res.rowcount or 0


def delete_all(db: Session, user_id: str) -> None:
    db.execute(delete(IntegrationWork).where(IntegrationWork.user_id == user_id))
    db.execute(delete(IntegrationConnection).where(IntegrationConnection.user_id == user_id))
    db.flush()


def work_dict(w: IntegrationWork) -> dict[str, Any]:
    return {"id": w.id, "source": w.source, "external_id": w.external_id, "doi": w.doi, "title": w.title,
            "abstract": w.abstract, "year": w.year, "topics": w.topics or [], "coauthor_keys": w.coauthor_keys or [],
            "cited_by_count": w.cited_by_count, "url": w.url, "unverified": bool(w.unverified)}


def conn_dict(c: IntegrationConnection) -> dict[str, Any]:
    return {"source": c.source, "status": c.status, "account_id": c.account_id, "consent_at": c.consent_at,
            "last_sync": c.last_sync, "unverified": bool(c.unverified), "display_name": c.display_name or ""}


def list_works(db: Session, user_id: str, source: str | None = None) -> list[IntegrationWork]:
    q = select(IntegrationWork).where(IntegrationWork.user_id == user_id)
    if source:
        q = q.where(IntegrationWork.source == source)
    return list(db.execute(q.order_by(IntegrationWork.year.desc().nullslast(), IntegrationWork.title)).scalars())


VERIFIED_SOURCES = ("orcid", "openalex")


def verified_orcid(db: Session, user_id: str) -> str | None:
    """The ORCID iD the member signed in with (set from the ORCID identity provider's claim at first sign-in), or
    None. An iD typed into a form is never 'verified': anyone can type anyone's iD."""
    user = db.get(User, user_id)
    return (user.orcid or None) if user else None


def is_verified(db: Session, c: IntegrationConnection) -> bool:
    orcid = verified_orcid(db, c.user_id)
    return bool(orcid) and not c.unverified and c.source in VERIFIED_SOURCES and c.account_id.strip() == orcid


def import_verified(db: Session, user_id: str, sources: list[str]) -> dict[str, Any]:
    """Onboarding's optional works import: connect (the request itself is the consent) and sync ORCID / OpenAlex
    using ONLY the iD from the member's ORCID sign-in, so imported works are tied to an identity ORCID verified.
    409 without an ORCID sign-in (the member can still connect a source by hand from Profile, unverified)."""
    orcid = verified_orcid(db, user_id)
    if not orcid:
        raise IntegrationError(409, "sign in with ORCID to import verified works; you can add works by hand later")
    wanted = [s for s in VERIFIED_SOURCES if s in set(sources)]
    if not wanted:
        raise IntegrationError(422, "choose orcid and/or openalex")
    counts: dict[str, int] = {}
    errors: dict[str, str] = {}
    for source in wanted:
        connect(db, user_id, source, True, orcid)
        try:
            counts[source] = sync(db, user_id, source)
        except IntegrationError as exc:  # one source down must not lose the other's works
            errors[source] = exc.detail
    return {"orcid": orcid, "imported": counts, "errors": errors,
            "works": [work_dict(w) | {"verified": True} for w in list_works(db, user_id) if w.source in counts]}

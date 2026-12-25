"""Posting a preprint: a deposit at Zenodo made by this server, or a package the author submits to another archive.

A deposit is a row that moves `sending -> published | failed`. The outside calls run after the database commit (side
effect `publishing.deposit`), save the archive's record id as soon as it exists and ask the archive before publishing,
so a lost connection or a second click never makes two public records. The dev stand-in runs inside the request."""
from __future__ import annotations

import logging
import re
from typing import Any

import httpx
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import events, sideeffects
from agora.core.errors import BadRequest, Conflict, Forbidden
from agora.core.models import User

from . import clients, doi
from .authors import listed_on, waiting
from .common import STATEMENT, authors_of, limit, lock, locked, require_author, seal, tell_authors
from .manuscripts import LICENSES, latest_version
from .models import PubAuthor, PubDeposit, PubManuscript, PubVersion

log = logging.getLogger("agora.publishing")
TARGETS = ("zenodo", "arxiv", "biorxiv", "medrxiv")
NAMES = {"zenodo": "Zenodo", "arxiv": "arXiv", "biorxiv": "bioRxiv", "medrxiv": "medRxiv"}
KIND, FEED_KIND = "publishing.deposit", "publishing.announce"
MAX_TRIES = 9
_ARXIV = re.compile(r"^(?:https?://arxiv\.org/abs/|arxiv:\s*)?((?:\d{4}\.\d{4,5}|[a-z-]+(?:\.[a-z]{2})?/\d{7}))(?:v\d+)?$", re.IGNORECASE)
_DOI = re.compile(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)?(10\.\d{4,9}/[^\s<>\"]+)$", re.IGNORECASE)


def zenodo_ready() -> bool:
    return clients.get_zenodo() is not None


def _creators(db: Session, authors: list[PubAuthor]) -> list[dict[str, str]]:
    out = []
    for a in authors:
        u = db.get(User, a.user_id) if a.user_id else None
        out.append({"name": a.name, **({"orcid": u.orcid} if u and u.orcid else {})})
    return out


def deposit_metadata(db: Session, ms: PubManuscript, v: PubVersion) -> dict[str, Any]:
    everyone = authors_of(db, ms.id)
    listed = listed_on(db, everyone, v)
    left_out = [a.name for a in everyone if a not in listed]
    md: dict[str, Any] = {
        "upload_type": "publication", "publication_type": "preprint", "title": ms.title,
        "description": ms.abstract or ms.title, "creators": _creators(db, listed), "keywords": ms.keywords,
        "license": LICENSES[ms.license], "access_right": "open", "version": str(v.number),
    }
    if ms.references:
        md["references"] = ms.references
    notes = ["Funding: " + "; ".join(ms.funding)] if ms.funding else []
    if left_out:
        notes.append("Authors of an earlier version who could not be asked about this one: " + "; ".join(left_out))
    if notes:
        md["notes"] = ". ".join(notes)
    earlier = db.scalars(select(PubVersion.doi).where(PubVersion.manuscript_id == ms.id, PubVersion.number < v.number,
                                                      PubVersion.doi.is_not(None)).order_by(PubVersion.number.desc())).first()
    if earlier:
        md["related_identifiers"] = [{"identifier": earlier, "relation": "isNewVersionOf"}]
    return md


def filename(ms: PubManuscript) -> str:
    return f"manuscript.{'md' if ms.fmt == 'markdown' else 'tex'}"


def package_for(db: Session, ms: PubManuscript, v: PubVersion, target: str) -> dict[str, Any]:
    name = NAMES[target]
    return {
        "target": target, "files": {filename(ms): v.sha256, "metadata.json": "see metadata"},
        "metadata": deposit_metadata(db, ms, v),
        "checklist": [
            f"Create or sign in to your own {name} account (the author submits; Agora does not submit for you).",
            "Upload the text and copy the title, authors and other details from the files prepared here.",
            "Check licence, categories and endorsement requirements on the server's current instructions.",
            "bioRxiv/medRxiv: confirm ethics and clinical-trial declarations." if target != "arxiv"
            else "arXiv: first-time submitters may need an endorsement; LaTeX sources must compile there.",
            "Paste the identifier you receive back into Agora to mark the preprint as posted.",
        ],
        "statement": f"{name} has no open deposit API for third parties as far as we know (unverified): "
                     "this is a prepared package, not a submission.",
    }


def unconfirmed(db: Session, ms: PubManuscript, v: PubVersion | None) -> list[str]:
    return [a.name for a in waiting(authors_of(db, ms.id), v.id if v else None)]


def post_preprint(db: Session, ms: PubManuscript, user_id: str, target: str = "zenodo", version_id: str | None = None,
                  post_to_feed: bool = False) -> dict[str, Any]:
    require_author(db, ms, user_id)
    if target not in TARGETS:
        raise BadRequest(f"target must be one of {', '.join(TARGETS)}")
    ms = locked(db, ms)
    if ms.status == "draft":
        raise Conflict("mark the manuscript ready first")
    if ms.status in ("withdrawn", "accepted", "published"):
        raise Conflict(f"this manuscript is {ms.status}")
    v = latest_version(db, ms.id)
    if v is None or (version_id and version_id != v.id):
        raise BadRequest("only the newest version can be posted")
    missing = unconfirmed(db, ms, v)
    if not authors_of(db, ms.id) or missing:
        raise Forbidden("every listed author must confirm authorship before any deposit"
                        + (f" (waiting: {', '.join(missing)})" if missing else ""))
    if v.doi:
        raise Conflict("this version is already posted")
    rows = db.scalars(select(PubDeposit).where(PubDeposit.version_id == v.id,
                                               PubDeposit.status.in_(("sending", "package_prepared", "failed")))).all()
    if any(d.status == "sending" for d in rows):
        raise Conflict("this version is already being sent")
    same = next((d for d in rows if d.target == target and d.status == "package_prepared"), None)
    if same is not None:
        return deposit_view(same)
    if target == "zenodo" and not zenodo_ready():
        raise HTTPException(status_code=503, detail="This server is not connected to Zenodo, so it cannot post for you. "
                                                    "You can prepare a package for another archive instead.")
    limit(db, user_id, "deposit", 20)
    v.seal_id = v.seal_id or seal(db, user_id, v.sha256, "manuscript_version", {"manuscript_id": ms.id, "version": v.number})
    dep = next((d for d in rows if d.target == target and d.status == "failed"), None)  # a retry goes on where it stopped
    if dep is None:
        dep = PubDeposit(manuscript_id=ms.id, version_id=v.id, target=target, status="", by_user=user_id)
        db.add(dep)
    dep.by_user, dep.post_to_feed, dep.error, dep.attempts = user_id, post_to_feed, "", 0
    if target != "zenodo":
        dep.status, dep.package = "package_prepared", package_for(db, ms, v, target)
        db.flush()
        return deposit_view(dep)
    dep.status = "sending"
    db.flush()
    z = clients.get_zenodo()
    if getattr(z, "offline", False):
        _send(db, dep, z)
    else:
        sideeffects.enqueue(db, KIND, {"deposit_id": dep.id}, key=f"{KIND}:{dep.id}")
    return deposit_view(dep)


def _send(db: Session, dep: PubDeposit, z: Any) -> None:
    ms, v = db.get(PubManuscript, dep.manuscript_id), db.get(PubVersion, dep.version_id)
    assert ms is not None and v is not None
    if dep.record_id:
        remote = z.get_deposition(dep.record_id)
    else:
        remote = z.create_deposition()
        dep.record_id = str(remote["id"])
        sideeffects.checkpoint(db)
    if not remote.get("submitted"):
        z.upload(remote, filename(ms), v.content.encode("utf-8"))
        z.set_metadata(remote, deposit_metadata(db, ms, v))
        remote = z.publish(remote)
    if not remote.get("doi"):
        raise clients.ClientError("zenodo", 502, "no DOI in the answer yet")
    dep.status, dep.doi, dep.error = "published", remote["doi"], ""
    after_posted(db, locked(db, ms), v, dep)  # not locked during the calls above, which can take a while


@sideeffects.handler(KIND, isolated=True)
def _deposit(db: Session, payload: dict[str, Any]) -> None:
    dep = lock(db, PubDeposit, payload["deposit_id"], "deposit")
    if dep.status != "sending":
        return
    z = clients.get_zenodo()
    if z is None:  # another process holds the credentials; the author can press "try again"
        raise sideeffects.Held("no Zenodo credentials here")
    try:
        _send(db, dep, z)
    except (clients.ClientError, httpx.HTTPError) as e:
        retry = e.transient if isinstance(e, clients.ClientError) else True
        dep.attempts += 1
        log.warning("deposit failed (%s), attempt %s", type(e).__name__, dep.attempts)
        if retry and dep.attempts < MAX_TRIES:
            dep.error = "Zenodo is not answering. We will try again by ourselves."
            sideeffects.checkpoint(db)
            raise
        dep.status = "failed"
        dep.error = ("Zenodo did not answer after several tries." if retry
                     else "Zenodo refused this deposit. Nothing was posted.")
        ms = db.get(PubManuscript, dep.manuscript_id)
        if ms is not None:
            tell_authors(db, ms, "deposit_failed", "The preprint could not be posted",
                         f"\"{ms.title[:120]}\": {dep.error}")
        db.flush()


def normalise_identifier(target: str, identifier: str) -> str:
    """The DOI for what the author typed. arXiv gives every paper the DOI 10.48550/arXiv.<id>."""
    text = identifier.strip()
    m = _ARXIV.match(text) if target == "arxiv" else None
    if m:
        return f"10.48550/arXiv.{m.group(1)}"
    d = _DOI.match(text)
    if d and len(d.group(1)) <= 128 and not doi.is_test(d.group(1)):
        return d.group(1).rstrip(".,;")
    raise BadRequest("that does not look like an arXiv number (such as 2612.00001)" if target == "arxiv"
                     else "that does not look like a DOI (it starts with 10.)")


def _package(db: Session, ms: PubManuscript, deposit_id: str) -> PubDeposit:
    dep = db.get(PubDeposit, deposit_id)
    if dep is None or dep.manuscript_id != ms.id:
        raise BadRequest("no pending package with that id")
    dep = lock(db, PubDeposit, deposit_id, "deposit")
    if dep.status == "cancelled":
        raise Conflict("these files are out of date: the manuscript changed after they were prepared, or somebody cancelled "
                       "them. Prepare them again once every author has confirmed")
    if dep.status != "package_prepared":
        raise BadRequest("no pending package with that id")
    return dep


def confirm_external_submission(db: Session, ms: PubManuscript, deposit_id: str, user_id: str, identifier: str,
                                post_to_feed: bool = False) -> dict[str, Any]:
    """The author reports the identifier (arXiv id, bioRxiv DOI) they received after submitting themselves. Agora
    checks its form only, not that the paper is there."""
    require_author(db, ms, user_id)
    ms = locked(db, ms)
    if ms.status == "withdrawn":
        raise Conflict("this paper was withdrawn")
    dep = _package(db, ms, deposit_id)
    v = db.get(PubVersion, dep.version_id)
    assert v is not None
    if v.doi:
        raise Conflict("this version is already posted")
    dep.doi, dep.status, dep.post_to_feed = normalise_identifier(dep.target, identifier), "published", post_to_feed
    after_posted(db, ms, v, dep)
    return deposit_view(dep)


def cancel(db: Session, ms: PubManuscript, deposit_id: str, user_id: str) -> None:
    """Throw away a prepared package or a failed deposit."""
    require_author(db, ms, user_id)
    dep = db.get(PubDeposit, deposit_id)
    if dep is None or dep.manuscript_id != ms.id:
        raise BadRequest("no such deposit")
    dep = lock(db, PubDeposit, deposit_id, "deposit")
    if dep.status not in ("package_prepared", "failed"):
        raise Conflict("this deposit can no longer be cancelled")
    dep.status = "cancelled"
    db.flush()


def _push_orcid(db: Session, ms: PubManuscript, dep: PubDeposit) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    orcid = clients.get_orcid()
    for a in authors_of(db, ms.id):
        u = db.get(User, a.user_id) if a.user_id else None
        if not a.orcid_consent or not u or not u.orcid:
            out.append({"user_id": a.user_id, "pushed": False, "reason": "no consent or no ORCID iD"})
        elif orcid is None:
            out.append({"user_id": a.user_id, "pushed": False, "reason": "this server cannot send to ORCID yet"})
        else:
            try:
                put = orcid.add_work(u.orcid, {"title": ms.title, "type": "preprint", "doi": dep.doi,
                                               "url": f"https://doi.org/{dep.doi}"})
                out.append({"user_id": a.user_id, "pushed": True, "put_code": put})
            except (clients.ClientError, httpx.HTTPError):
                out.append({"user_id": a.user_id, "pushed": False, "reason": "ORCID push failed"})
    return out


def after_posted(db: Session, ms: PubManuscript, v: PubVersion, dep: PubDeposit) -> None:
    v.doi = dep.doi
    ms.doi = ms.doi or dep.doi
    if ms.status in ("draft", "ready"):
        ms.status = "preprint_posted"
    dep.orcid_results = _push_orcid(db, ms, dep)
    if dep.post_to_feed:
        sideeffects.enqueue(db, FEED_KIND, {"deposit_id": dep.id}, key=f"{FEED_KIND}:{dep.id}")
    events.publish(db, "publishing.preprint_posted", {"manuscript_id": ms.id, "doi": dep.doi, "group_id": ms.group_id})
    db.flush()
    tell_authors(db, ms, "preprint_posted", "Your preprint is posted", f"\"{ms.title[:120]}\" is public now.")


@sideeffects.handler(FEED_KIND)
def _announce(db: Session, payload: dict[str, Any]) -> None:
    from agora.core.bridge import post_status_and_publish
    from agora.modules.moderation import api as moderation

    dep = db.get(PubDeposit, payload["deposit_id"])
    ms = db.get(PubManuscript, dep.manuscript_id) if dep else None
    who = db.get(User, dep.by_user) if dep and dep.by_user else None
    if dep is None or ms is None or who is None or who.status != "active" or not who.mastodon_account_id:
        return
    where = f"(test record {dep.doi}, does not open)" if doi.is_test(dep.doi) else f"https://doi.org/{dep.doi}"
    if moderation.check_text(ms.title)[0]:
        post_status_and_publish(db, who.id, who.mastodon_account_id, f"New preprint: {ms.title[:300]} {where}")


def deposits_of(db: Session, manuscript_id: str) -> list[PubDeposit]:
    return list(db.scalars(select(PubDeposit).where(PubDeposit.manuscript_id == manuscript_id,
                                                    PubDeposit.status != "cancelled")
                           .order_by(PubDeposit.created_at.desc()).limit(50)))


def deposit_view(d: PubDeposit) -> dict[str, Any]:
    return {"id": d.id, "manuscript_id": d.manuscript_id, "version_id": d.version_id, "target": d.target,
            "target_name": NAMES.get(d.target, d.target), "status": d.status, "doi": d.doi, "is_test": doi.is_test(d.doi),
            "error": d.error, "package": d.package if d.status == "package_prepared" else None,
            "orcid": d.orcid_results or [], "created_at": d.created_at.isoformat() if d.created_at else None,
            "statement": STATEMENT}

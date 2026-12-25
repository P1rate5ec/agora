"""Did this person really work with this lab? Checked by Agora, never taken from what the person says.

- `coauthorship`: a publication import verified against the member's ORCID sign-in, whose author list, as the index
  publishes it, names BOTH the member's ORCID iD and the lab head's. Works a member only claims (`unverified`) do not
  count. Neither does a paper in one's own ORCID record without such an author list: anyone can add those. Papers
  with very long author lists are left out: they say nothing about working in one lab.
- `orcid_employment`: a job record an organisation (not the person) put in the member's ORCID record, at the lab's
  institution, with a department or role that names the lab.

An institution's e-mail address is not evidence: it shows the institution, never the lab."""
from __future__ import annotations

import re

import httpx
from fastapi import HTTPException
from sqlalchemy.orm import Session

from . import orcid
from .models import Lab

EVIDENCE = ("coauthorship", "orcid_employment")
MAX_AUTHORS = 30


def own_orcid(db: Session, user_id: str) -> str:
    """The iD the member signed in with (never one they typed), or ""."""
    from agora.modules.integrations import api as integrations

    return orcid.normalise(integrations.verified_orcid(db, user_id))


def coauthored(db: Session, user_id: str, lab: Lab) -> bool:
    from agora.modules.integrations import api as integrations

    me = own_orcid(db, user_id)
    if not me or me == lab.pi_orcid:
        return False
    for w in integrations.works_for(db, user_id):
        if w.get("unverified") is not False or len(w.get("coauthor_keys") or []) > MAX_AUTHORS:
            continue
        if {me, lab.pi_orcid} <= {orcid.normalise(k) for k in w.get("coauthor_keys") or []}:
            return True
    return False


def _words(text: str) -> str:
    return " " + " ".join(re.findall(r"\w+", text.casefold())) + " "


def employed(db: Session, user_id: str, lab: Lab) -> bool:
    me = own_orcid(db, user_id)
    if not me or not _words(lab.institution).strip() or not _words(lab.name).strip():
        return False
    try:
        records = orcid.client().employments(me)
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(status_code=503, detail="ORCID is not answering right now. Please try again later.") from exc
    return any(r.asserted_by_org and _words(r.organisation) == _words(lab.institution)
               and _words(lab.name) in _words(f"{r.department} | {r.role}") for r in records)


def holds(db: Session, user_id: str, lab: Lab, kind: str) -> bool:
    if kind == "coauthorship":
        return coauthored(db, user_id, lab)
    return employed(db, user_id, lab) if kind == "orcid_employment" else False

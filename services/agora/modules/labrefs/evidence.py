"""Did this person really work with this lab? Checked by Agora, never taken from what the person says.

- `coauthorship`: a publication import verified against the member's ORCID sign-in, whose author list, as the index
  publishes it, names BOTH the member's ORCID iD and the lab head's. Works a member only claims (`unverified`) do not
  count. Neither does a paper in one's own ORCID record without such an author list: anyone can add those. Papers
  with very long author lists are left out: they say nothing about working in one lab.
- `orcid_employment`: a job record an organisation (not the person) put in the member's ORCID record, at the lab's
  institution, with a department or role that names the lab. Only for a lab whose name says which lab it is: "Department
  of Chemistry" is in the job record of everybody who ever worked there (`distinctive`).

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


# Words that say what kind of place something is, or its subject, but not which lab. Lower case, singular or plural.
_KIND = frozenset(re.findall(r"\w+", """
 a an and at de der des die di du e el et for für in la le of on op the und van von y
 academic academy area building campus center centre chair clinic college core department departement departamento dept
 division facility faculty fakultät floor foundation graduate group grp hospital institut institute instituto institution
 klinik lab laboratoire laboratorio laboratory labor main national office programme program project research researcher
 school section sector service staff state studies study team technical technology the theme tower undergraduate unit
 universidad universität université university wing working
"""))
_SUBJECT = frozenset(re.findall(r"\w+", """
 assistant associate doctoral director fellow investigator lecturer manager member phd pi postdoc postdoctoral
 principal prof professor scientist senior junior student technician
 aerospace agricultural agriculture analysis analytical animal anthropology applied archaeology architecture art artificial
 astronomy astrophysics atmospheric behavioral behavioural biochemical biochemistry bioengineering bioinformatic biological
 biology biomedical biomedicine biophysics biostatistic biotechnology botany business cancer cardiology cell cellular chemical
 chemistry child civil climate clinical cognition cognitive communication community computational computer computing culture
 data dentistry dermatology development developmental digital disease earth ecology economic economy education educational
 electrical electronic energy engineering english environment environmental epidemiology evolution evolutionary experimental
 film finance food forestry general genetic genomic geography geology geophysics global health history human humanities
 imaging immunology industrial infection infectious informatic information inorganic integrative intelligence international
 language law learning life linguistic literature machine management marine material mathematic mathematical mathematics
 mechanical medical medicine metabolism microbiology mind model modeling modelling molecular music nanoscience
 nanotechnology natural network neurobiology neurology neuroscience nuclear nursing nutrition ocean oncology optic organic
 paediatric paediatrics pathology pediatric pediatrics pharmacology pharmacy philosophy physical physic physics physiology
 plant policy political politics polymer population process protein psychiatry psychology public quantum radiology religion
 robotic science scientific security social society sociology software soil space statistic statistical structural surgery
 sustainability sustainable synthetic system theology theoretical theory therapy translational urban veterinary virology vision
 water zoology
"""))


def is_a_name(name: str) -> bool:
    """False for "Department" or "The Research Group": words any lab could use."""
    return any(not {w, w.rstrip("s")} & _KIND for w in _words(name).split())


def distinctive(name: str, institution: str = "") -> bool:
    """Does the name say WHICH lab, once its kind, its subject and the institution are taken away? Being strict only
    costs a member the job-record check; a joint paper still counts."""
    own = set(_words(institution).split())
    left = [w for w in _words(name).split() if w not in own and not {w, w.rstrip("s")} & (_KIND | _SUBJECT)]
    return any(len(w) > 1 and not w.isdigit() for w in left)


def employed(db: Session, user_id: str, lab: Lab) -> bool:
    me = own_orcid(db, user_id)
    if not me or not _words(lab.institution).strip() or not distinctive(lab.name, lab.institution):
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

"""Wording help: names of papers, people and labs in a question, and things in an answer's note that point to a group.

A tally about a named paper or person can hurt someone and says little about the method, so the member is asked to
reword before it is sent (they may still send it). These are simple patterns: they miss some names and flag some
harmless words, which is why they warn and never decide.
"""
from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups as core_groups
from agora.core.errors import BadRequest, Conflict
from agora.core.models import User

_NOT_NAMES = (r"(?!(?:January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|"
              r"Mar|Apr|Jun|Jul|Aug|Sept?|Oct|Nov|Dec|Spring|Summer|Autumn|Fall|Winter|In|Since|Before|After|From|"
              r"Until|During|By|Around|Version|Python|Windows|Office|Room|Step|Table|Figure)\b)")
_NAME = r"[A-Z][a-z\u00c0-\u024f]+(?:-[A-Z][a-z\u00c0-\u024f]+)?"
_PAPER = [re.compile(p) for p in (
    r"\b10\.\d{4,9}/\S+", r"(?i:\barxiv\b|\bpmid\b|\bdoi\b)", r"\bet al\b",
    rf"\b{_NOT_NAMES}{_NAME}(?:\s+(?:and|&)\s+{_NAME})?,?\s*\(?(?:19|20)\d\d[a-z]?\b",
)]
_PERSON = [re.compile(p) for p in (
    rf"\b(?:Dr|Prof|Professor|Mr|Mrs|Ms)\.?\s+{_NAME}",
    rf"\b(?!Student)(?!Parkinson)(?!Alzheimer){_NAME}(?:'s|\u2019s)\s+(?:lab|group|team|paper|protocol|method|results?|study|work)\b",
    rf"\b(?:the|The)\s+{_NAME}\s+(?:lab|group|team)\b",
)]
_LINK = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
_CONTACT = [re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), re.compile(r"(?<!\w)\+?\d[\d\s().-]{8,}\d(?!\w)"),
            re.compile(r"(?<![\w@])@[A-Za-z0-9_.]{3,}")]

MESSAGES = {
    "paper": "This seems to name a paper. Describe the method, material or conditions instead, for example "
             "\u201cthis antibody at 1:1000 on frozen tissue\u201d.",
    "person": "This seems to name a person or a lab. Ask about the method, not about who used it.",
    "link": "This has a link. Describe what it says instead.",
    "own_group": "Your note has your group's name in it, so the asker could tell who you are.",
    "member": "Your note names someone in your group, so the asker could tell who you are.",
}


def flags(text: str) -> list[str]:
    out = [code for code, pats in (("paper", _PAPER), ("person", _PERSON)) if any(p.search(text) for p in pats)]
    if _LINK.search(text):
        out.append("link")
    return out


def _has(text: str, name: str | None) -> bool:
    name = " ".join((name or "").split())
    return len(name) >= 4 and re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text, re.IGNORECASE) is not None


def note_flags(db: Session, group_id: str, note: str) -> list[str]:
    out = flags(note)
    text = " ".join(note.split())
    if _has(text, core_groups.get_group(db, group_id).name):
        out.append("own_group")
    names = db.execute(select(User.display_name).where(User.id.in_(core_groups.member_ids(db, group_id)))).scalars()
    if any(_has(text, n) for n in names):
        out.append("member")
    return out


def warnings(codes: list[str]) -> list[dict[str, str]]:
    return [{"code": c, "message": MESSAGES[c]} for c in codes]


def require_ok(codes: list[str], confirmed: bool) -> None:
    if codes and not confirmed:
        raise Conflict("Please check the wording first. " + " ".join(MESSAGES[c] for c in codes))


def refuse_contact(note: str) -> None:
    """A note is shown word for word to someone who must not learn who wrote it."""
    if _LINK.search(note) or any(p.search(note) for p in _CONTACT):
        raise BadRequest("a note cannot contain a link, an email address, a phone number or a handle: "
                         "it would tell the asker who you are")

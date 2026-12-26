"""Text checks: cleaning, and the tripwire against statements about named people. A tripwire, not a guarantee:
it cannot recognise nicknames, descriptions or names in scripts without capital letters (moderation and legal review
remain necessary, and the screen says so)."""
from __future__ import annotations

import itertools
import re
import unicodedata

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.models import User

_HONORIFIC = re.compile(r"\b(Dr|Prof|Professor|Mr|Mrs|Ms|Mx|Sir|Dame)\.?\s+[^\W\d_a-z]")
_HONORIFIC_ANY_CASE = re.compile(r"(?i)\b(dr|prof|mr|mrs)\.\s*[^\W\d_]{2,}")
_HANDLE = re.compile(r"(?<![\w@])@[\w.]{2,}")
_EMAIL = re.compile(r"\S+@\S+\.\w+")
_POSSESSIVE = re.compile(r"\b([^\W\d_]{2,})['\u2019]s\s+(lab|group|team|student|postdoc|paper)\b")
_WORD = re.compile(r"[^\W\d_]+")
_TOKEN = re.compile(r"[^\W_]+")  # names may hold digits
_ORG_WORDS = {
    "the", "a", "an", "in", "on", "at", "our", "my", "most", "many", "all", "if", "when", "for", "every", "any",
    "university", "institute", "lab", "laboratory", "society", "foundation", "council", "agency", "journal",
    "national", "research", "science", "health", "medical", "center", "centre", "college", "school", "office",
    "european", "american", "canadian", "british", "royal", "federal", "department", "ministry", "trust", "fund",
}


def clean(text: str) -> str:
    """NFKC, no control or invisible characters, single spaces."""
    t = unicodedata.normalize("NFKC", text or "")
    t = "".join(" " if c.isspace() else c for c in t if c.isspace() or unicodedata.category(c)[0] != "C")
    return " ".join(t.split())


def _title_word(w: str) -> bool:
    return len(w) >= 2 and w[0].isupper() and w[1:].islower()


def names_individual(text: str, allowed: frozenset[str] = frozenset()) -> bool:
    """`allowed`: lower-case words that are verified scope terms (an instrument or venue name), never people."""
    if _HONORIFIC.search(text) or _HONORIFIC_ANY_CASE.search(text) or _HANDLE.search(text) or _EMAIL.search(text):
        return True
    for owner, _ in _POSSESSIVE.findall(text):
        if owner[0].isupper() and owner.lower() not in _ORG_WORDS | allowed:
            return True
    for part in re.split(r"[^\w\s\u2019'-]+", text):  # a capitalised pair never spans punctuation
        words = _WORD.findall(part)
        for a, b in itertools.pairwise(words):
            if not (_title_word(a) and _title_word(b)):
                continue
            if a.lower() in _ORG_WORDS or b.lower() in _ORG_WORDS or (a.lower() in allowed and b.lower() in allowed):
                continue
            return True
    return False


def names_member(db: Session, text: str) -> bool:
    """The full name of an Agora member (two words or more, or a name in a script without capitals), in any case."""
    hay = f" {' '.join(_TOKEN.findall(text.casefold()))} "
    squeezed = text.casefold()
    for name in db.scalars(select(User.display_name).where(User.is_agent.is_(False))):
        words = _TOKEN.findall((name or "").casefold())
        if len(words) >= 2 and f" {' '.join(words)} " in hay:
            return True
        if len(words) == 1 and len(words[0]) >= 2 and not words[0][0].isascii() and words[0] in squeezed \
                and words[0].upper() == words[0]:
            return True
    return False

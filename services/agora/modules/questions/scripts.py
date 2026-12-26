"""Tags, community addresses and word matching for text in any script.

Accents are a spelling variant on Latin and Greek letters only and fold away there ("génétique" = "genetique");
other scripts keep their marks, which make another letter or vowel. ASCII text comes out as it always did, so stored
tags and addresses are unchanged. Words come from `agora.core.embeddings`, as everywhere else."""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from urllib.parse import quote

from agora.core.embeddings import is_word, surfaces, tokenize

_LETTERS = str.maketrans({"ø": "o", "ł": "l", "đ": "d", "ħ": "h", "æ": "ae", "œ": "oe", "ß": "ss", "ı": "i"})
STOP = frozenset(["the", "and", "for", "with", "that", "this", "what", "how", "why", "who", "when", "where", "which", "does", "are", "can", "any", "is", "it", "of", "to", "in", "on", "a", "an", "do", "i", "we", "you", "be", "or", "there", "has", "have", "from", "about", "into", "your", "my", "our", "their"])
# Words that say nothing about a question's subject, so they must not make two questions "similar".
_FILLER = frozenset(["de", "la", "le", "les", "des", "du", "un", "une", "et", "en", "el", "los", "las", "del", "der",
                     "das", "und", "il", "lo", "如何", "什么", "怎么", "为什", "可以", "是否", "哪些", "么样"])


def _keeps(ch: str, extra: str) -> bool:
    return ch.isalpha() or ch.isdecimal() or unicodedata.category(ch)[0] == "M" or ch in extra


def fold(text: str) -> str:
    """Lower case, one form for full-width and composed characters, no invisible ones, no Latin or Greek accents."""
    out: list[str] = []
    drop_marks = False
    for ch in unicodedata.normalize("NFD", unicodedata.normalize("NFKC", text).lower()):
        kind = unicodedata.category(ch)
        if kind[0] == "C" or "\ufe00" <= ch <= "\ufe0f":
            continue
        if kind[0] == "M":
            if not drop_marks:
                out.append(ch)
            continue
        drop_marks = ch < "\u0250" or "\u0370" <= ch < "\u0400"
        out.append(ch)
    return unicodedata.normalize("NFC", "".join(out)).translate(_LETTERS)


def joined(text: str, extra: str, limit: int) -> str:
    """The folded text with every run of other characters turned into one "-", at most `limit` characters."""
    out: list[str] = []
    gap = False
    for ch in fold(text.strip()):
        if _keeps(ch, extra) and not (not out and unicodedata.category(ch)[0] == "M"):
            if gap:
                out.append("-")
            out.append(ch)
            gap = False
        else:
            gap = True
    if gap:
        out.append("-")
    cut = "".join(out).strip("-")
    end = min(limit, len(cut))
    while 0 < end < len(cut) and unicodedata.category(cut[end])[0] == "M":  # never cut a letter from its mark
        end -= 1
    return cut[:end]


def clean_tag(value: str) -> str:
    return joined(str(value), "+#.-", 32)


def address(value: str) -> str:
    """A community address as it is stored and looked up."""
    return fold((value or "").strip())


def address_ok(raw: str) -> bool:
    """3 to 40 letters or digits of any script, single hyphens between them; 2 are enough in Chinese, Japanese
    and Korean. No invisible characters and no word that mixes alphabets."""
    from agora.modules.profile import api as profile

    slug = address(raw)
    if profile.has_invisible(raw.strip()) or profile.mixes_scripts(slug):
        return False
    short = 2 if slug and all(re.match("[぀-ヿ㐀-鿿가-힣]", c) for c in slug) else 3
    return (short <= len(slug) <= 40 and "--" not in slug and not slug.startswith("-") and not slug.endswith("-")
            and unicodedata.category(slug[0])[0] != "M" and all(_keeps(c, "-") for c in slug))


def community_url(slug: str) -> str:
    return f"/questions?c={quote(slug)}"


# ---------------------------------------------------------------- words
def words(text: str, limit: int = 8) -> list[str]:
    """What a list search looks for inside titles and bodies: words as written (lower case). Scripts without spaces,
    and Korean, give their pairs of neighbouring characters."""
    runs = "".join(c if _keeps(c, "+#.-_") else " " for c in unicodedata.normalize("NFC", (text or "").lower())).split()
    out: list[str] = []
    for run in runs:
        parts = [run.strip(".-")] if is_word(run) else list(surfaces(run).values())
        for w in parts:
            if (len(w) >= 2 or not is_word(w)) and w and w not in STOP and w not in out:
                out.append(w)
    return out[:limit]


def stem(word: str) -> str:
    """A word without its common English ending, so "replicated" finds "replicating" and "studies" finds "study"."""
    for end, put in (("ies", "y"), ("ing", ""), ("ed", ""), ("es", ""), ("s", ""), ("e", "")):
        if word.endswith(end) and len(word) - len(end) >= 4 and not word.endswith("ss"):
            return word[: -len(end)] + put
    return word


@lru_cache(maxsize=4096)
def keys(text: str) -> frozenset[str]:
    """What two questions are compared by: the shared word rules (accents folded, endings off), plus "c#"."""
    found = tokenize(text) + re.findall(r"(?<![a-z0-9])[a-z]#", text.lower())
    return frozenset(stem(w) for w in found if w not in STOP and w not in _FILLER)

"""Small text helpers shared by the search sources: matching, scoring and plain-text snippets."""
from __future__ import annotations

import re
import unicodedata
from typing import Any

SNIPPET_LEN = 160
_WS = re.compile(r"\s+")
_MD = re.compile(r"[*_`#>~]+")
MAX_WORDS = 8
MIN_WORD = 3  # service.MIN_QUERY
FUZZY_MIN_LEN = 4
_SPLIT = re.compile(r"[\s,;/\-]+")
_EDGE = ".:!?\"'()[]{}…«»“”‘’"
_LETTERS = str.maketrans({"ø": "o", "ł": "l", "đ": "d", "ħ": "h", "æ": "ae", "œ": "oe", "ß": "ss", "ı": "i"})


_CJK = re.compile("[々぀-ヿ㐀-䶿一-鿿豈-\ufaff가-힣\U00020000-\U000323af]+")


def cjk_word(value: str) -> bool:
    """Two or more Chinese, Japanese or Korean characters: most words there are two, so that is enough to search."""
    return len(value) >= 2 and _CJK.fullmatch(value) is not None


def word_list(value: str) -> list[str]:
    """The words of a text. Vowel and tone signs belong to their letter, so Hindi and Thai words stay whole."""
    return "".join(c if c.isalnum() or c == "_" or unicodedata.category(c)[0] == "M" else " " for c in value).split()


def fold(value: str) -> str:
    """Lower case with Latin and Greek accents removed; other scripts keep their marks (they change the letter)."""
    out: list[str] = []
    base_has_accents = False
    for ch in unicodedata.normalize("NFKD", value.lower()):
        if unicodedata.combining(ch):
            if base_has_accents:
                continue
        else:
            base_has_accents = unicodedata.name(ch, "").startswith(("LATIN", "GREEK"))
        out.append(ch)
    return unicodedata.normalize("NFC", "".join(out)).translate(_LETTERS)


def query_words(q: str) -> list[str]:
    """The words of a query (at most MAX_WORDS). When none is MIN_WORD long (or a two-character Chinese, Japanese or
    Korean word) the query is kept whole, so punctuation cannot turn it into a broader search than the minimum query
    length allows."""
    words = [w for w in (part.strip(_EDGE) for part in _SPLIT.split(q)) if w]
    return words[:MAX_WORDS] if any(len(w) >= MIN_WORD or cjk_word(w) for w in words) else [q]


def _one_typo(a: str, b: str, allowed: int) -> bool:
    """Edit distance (insert, delete, change, swap of neighbours) between `a` and `b` is at most `allowed`."""
    if abs(len(a) - len(b)) > allowed:
        return False
    prev2: list[int] = []
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        row = [i]
        for j, cb in enumerate(b, 1):
            best = min(prev[j] + 1, row[j - 1] + 1, prev[j - 1] + (ca != cb))
            if i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                best = min(best, prev2[j - 2] + 1)
            row.append(best)
        prev2, prev = prev, row
    return prev[-1] <= allowed


def word_in(word: str, haystack: str, typos: bool = False) -> bool:
    """`word` (folded) is part of `haystack` (folded), or with `typos` a likely misspelling of one of its words."""
    if word in haystack:
        return True
    if not typos or len(word) < FUZZY_MIN_LEN or not word.isalpha():
        return False
    allowed = 2 if len(word) >= 8 else 1
    return any(_one_typo(word, token, allowed) for token in word_list(haystack))


def doc_score(title: str, body: str, q: str) -> float:
    """title_score when the whole query is in the title; else by where the words are (typo matches last)."""
    score = title_score(title, q)
    if score:
        return score
    words = [fold(w) for w in query_words(q)]
    head = fold(plain(title))
    if all(w in head for w in words):
        return 0.65
    whole = f"{head} {fold(plain(body))}"
    return 0.5 if all(w in whole for w in words) else 0.35


def plain(value: Any) -> str:
    """Flatten a str or list of str into one line of plain text (light markdown removed)."""
    if isinstance(value, (list, tuple)):
        value = ", ".join(str(v) for v in value if v)
    return _WS.sub(" ", _MD.sub("", str(value or ""))).strip()


def contains(haystack: Any, q: str) -> bool:
    return bool(q) and fold(q) in fold(plain(haystack))


def title_score(title: str, q: str) -> float:
    """1.0 exact, 0.9 prefix, 0.8 word prefix, 0.7 substring, 0 otherwise (case-insensitive)."""
    t, ql = fold(plain(title)), fold(q)
    if not ql or not t:
        return 0.0
    if t == ql:
        return 1.0
    if t.startswith(ql):
        return 0.9
    if any(w.startswith(ql) for w in t.split()):
        return 0.8
    return 0.7 if ql in t else 0.0


def snippet(text: Any, q: str, length: int = SNIPPET_LEN) -> str:
    """A plain-text window of `text` around the first match of `q` (or its start). Clients escape it."""
    s = plain(text)
    if len(s) <= length:
        return s
    low = fold(s)
    needles = [fold(q), *(fold(w) for w in query_words(q))] if q else []
    i = next((at for n in needles if n and (at := low.find(n)) >= 0), -1)
    start = max(0, i - length // 3) if i >= 0 else 0
    out = s[start:start + length].strip()
    return ("…" if start > 0 else "") + out + ("…" if start + length < len(s) else "")


def like_pattern(q: str) -> str:
    """`%q%` for SQL LIKE with the wildcard characters escaped (use escape="\\")."""
    return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def result(type_: str, id_: str, title: str, snippet_: str, url: str, score: float, **extra: Any) -> dict[str, Any]:
    return {"type": type_, "id": id_, "title": plain(title)[:200], "snippet": snippet_, "url": url,
            "score": round(float(score), 4), **extra}

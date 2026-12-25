"""Text comparison for every script: used by the content filter (filter.py) and by members' muted words (safety.py).

Three views of a text, from strict to loose. Each is only used where it cannot hit ordinary writing:

- `plain`     one spelling per letter: compatibility forms (full-width, "mathematical" letters), case and composed or
              decomposed accents compare equal, and invisible characters are dropped. Accents still count.
- `lookalike` `plain`, with Cyrillic, Greek and similar letters that look Latin read as Latin, but only in a word that
              already mixes them with Latin letters, or in a text that has no real Cyrillic or Greek in it. A Russian or
              Greek sentence is never read as Latin.
- `loose`     `lookalike` without accents and with digits inside words read as letters ("k1ll"). Only for phrases of two
              or more words: a single short word would hit names, initials and other languages.

`contains` finds a phrase as a whole word in any script: a combining mark belongs to its letter, scripts written without
spaces (Chinese, Japanese, Thai, ...) need no space around the phrase, and Korean particles may follow it.
"""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

# Letters that look like a Latin letter in at least one case, after case folding.
_LOOKALIKE = dict(zip(
    "авеікмнорстухјѕԁһӏԛԝ" "αβεικνορτυχηγω" "օսհ" "ɑɡıɪᴀʙᴄᴅᴇɢʜᴊᴋʟᴍɴᴏᴘʀᴛᴜᴠᴡʏᴢ",
    "abeikmhopctyxjsdhlqw" "abeikvoptuxnyw" "ouh" "agiiabcdeghjklmnoprtuvwyz", strict=True))
_LOOKALIKE_TABLE = {ord(k): v for k, v in _LOOKALIKE.items()}
_DIGIT_TABLES = tuple(str.maketrans("013457@$", f"o{one}east" + "as") for one in "il")
_FILLERS = frozenset("\u034f\u115f\u1160\u17b4\u17b5\u3164\uffa0")
_WORD_RUN = re.compile(r"[^\W\d_]+")
_LATIN = re.compile(r"[a-z]")
_JOIN = r"(?:\s+|[._*~|\-]+)"  # "kill yourself", "kill-yourself", "kill_yourself"; never ". " (two sentences)


def _invisible(ch: str) -> bool:
    return (unicodedata.category(ch) == "Cf" or ch in _FILLERS or "\ufe00" <= ch <= "\ufe0f"
            or "\U000e0100" <= ch <= "\U000e01ef")


def visible(text: str) -> str:
    """Compatibility forms made ordinary and invisible characters dropped; case and accents stay."""
    if text.isascii():
        return text
    return "".join(c for c in unicodedata.normalize("NFKC", text) if not _invisible(c))


def plain(text: str) -> str:
    if text.isascii():
        return text.lower()
    return unicodedata.normalize("NFC", visible(text).casefold())


def _foreign(ch: str) -> bool:
    """A Cyrillic or Greek letter without a Latin twin: the text really is in that script."""
    return ("\u0370" <= ch <= "\u052f" or "\u1f00" <= ch <= "\u1fff") and ch.isalpha() and ch not in _LOOKALIKE


def lookalike(plain_text: str) -> str:
    """Input: the output of `plain`."""
    if plain_text.isascii():
        return plain_text
    really_foreign = any(_foreign(c) for c in plain_text)

    def fold(m: re.Match[str]) -> str:
        word = m.group()
        if word.isascii() or (really_foreign and not _LATIN.search(word)):
            return word
        return word.translate(_LOOKALIKE_TABLE)

    return _WORD_RUN.sub(fold, plain_text)


def no_accents(text: str) -> str:
    """Latin-style accents off. Vowel signs of other scripts (Hindi, Arabic, Thai, ...) are letters and stay."""
    if text.isascii():
        return text
    out = "".join(c for c in unicodedata.normalize("NFD", text) if not "\u0300" <= c <= "\u036f")
    return unicodedata.normalize("NFC", out)


def loose(lookalike_text: str) -> tuple[str, ...]:
    """Input: the output of `lookalike`. One reading per meaning of the digit 1 (i or l)."""
    bare = no_accents(lookalike_text)

    def read(table: dict[int, str]) -> str:
        return re.sub(r"\S+", lambda m: m.group().translate(table) if _LATIN.search(m.group()) else m.group(), bare)

    return tuple(dict.fromkeys(read(t) for t in _DIGIT_TABLES))


# ---- whole-word search in any script
def _mark(ch: str) -> bool:
    return unicodedata.category(ch).startswith("M")


def _word_char(ch: str) -> bool:
    return ch.isalnum() or ch == "_" or _mark(ch)


def _katakana(ch: str) -> bool:
    return "\u30a1" <= ch <= "\u30ff" or "\u31f0" <= ch <= "\u31ff"


def _hangul(ch: str) -> bool:
    return "\uac00" <= ch <= "\ud7a3"


def unspaced(ch: str) -> bool:
    """A letter of a script written without spaces between words."""
    return ("\u0e00" <= ch <= "\u0eff" or "\u1000" <= ch <= "\u109f" or "\u1780" <= ch <= "\u17ff"
            or "\u3005" <= ch <= "\u3007" or "\u3041" <= ch <= "\u30ff" or "\u31f0" <= ch <= "\u31ff"
            or "\u3400" <= ch <= "\u9fff" or "\uf900" <= ch <= "\ufaff" or "\U00020000" <= ch <= "\U0003ffff")


def _edge(inside: str, outside: str, *, after: bool, syllables: int) -> bool:
    """May a phrase whose first or last character is `inside` stop next to `outside`?"""
    if not outside or not _word_char(inside) or not _word_char(outside):
        return not (after and outside and _mark(outside))
    if after and _mark(outside):
        return False
    if _katakana(inside) and _katakana(outside):
        return False
    if unspaced(inside) or unspaced(outside):
        return True
    return after and syllables >= 2 and _hangul(inside) and _hangul(outside)


@lru_cache(maxsize=4096)
def _pattern(phrase: str, join: str) -> re.Pattern[str]:
    return re.compile(join.join(map(re.escape, phrase.split())))


def contains(haystack: str, phrase: str, *, joined: bool = False) -> bool:
    """`phrase` as a whole word or phrase in `haystack` (both already folded the same way). `joined`: the words may
    also be joined by hyphens, dots or underscores."""
    if not phrase.strip():
        return False
    pat = _pattern(phrase, _JOIN if joined else r"\s+")
    pos = 0
    while m := pat.search(haystack, pos):
        start, end = m.span()
        before, after = haystack[start - 1] if start else "", haystack[end] if end < len(haystack) else ""
        if (_edge(haystack[start], before, after=False, syllables=0)
                and _edge(haystack[end - 1], after, after=True, syllables=len(phrase))):
            return True
        pos = start + 1
    return False

"""Rules for chosen names and addresses (pen names here, community addresses in questions), for every script.

- `mixes_scripts`: a word written with letters of two scripts ("Jоhn" with a Cyrillic о). Latin next to Chinese,
  Japanese or Korean is normal writing ("AI研究") and allowed.
- `skeleton`: the form two names are compared in, so spacing, accents, full-width forms and letters that look alike
  in another alphabet do not make a different name.
- `bad_pen_name`: why a new pen name is refused, or None."""
from __future__ import annotations

import re
import unicodedata

MAX_PEN_NAME = 60
_MAX_MARKS = 4  # on one letter; real writing needs at most two or three
_SEPARATORS = " _.-"
# Letters that show nothing on screen, although Unicode files them as letters or marks.
_BLANK = frozenset("\u034f\u115f\u1160\u17b4\u17b5\u180b\u180c\u180d\u180f\u3164\uffa0")
_EAST = frozenset({"CJK", "HIRAGANA", "KATAKANA", "HANGUL", "BOPOMOFO", "IDEOGRAPHIC", "HANGZHOU"})
_NAMED_APART = {"KATAKANA-HIRAGANA": "KATAKANA", "MODIFIER": "LATIN"}
# What a lower-case, accent-free letter of another alphabet (or a digit) is easily taken for.
_LOOKS_LIKE = str.maketrans({
    "а": "a", "е": "e", "к": "k", "м": "m", "о": "o", "р": "p", "с": "c", "т": "t", "у": "y", "х": "x", "і": "i",
    "ј": "j", "ѕ": "s", "һ": "h", "ԁ": "d", "ԛ": "q", "ԝ": "w", "ӏ": "l",
    "α": "a", "ο": "o", "ν": "v", "ρ": "p", "ι": "i", "κ": "k", "υ": "u", "χ": "x", "ε": "e", "τ": "t",
    "ı": "i", "ɑ": "a", "ɡ": "g", "ø": "o", "ł": "l", "đ": "d", "0": "o", "1": "l"})
_SPLIT = re.compile(r"[ _.\-]+")


def is_mark(ch: str) -> bool:
    return unicodedata.category(ch)[0] == "M"


def is_blank(ch: str) -> bool:
    """A character nobody can see: controls, joiners, direction marks, variation selectors, filler letters."""
    return unicodedata.category(ch)[0] == "C" or ch in _BLANK or "\ufe00" <= ch <= "\ufe0f" or "\U000e0100" <= ch


def _script(ch: str) -> str:
    first = unicodedata.name(ch, "?").split(" ", 1)[0]
    first = _NAMED_APART.get(first, first)
    return "EAST" if first in _EAST else first


def mixes_scripts(text: str) -> bool:
    for word in _SPLIT.split(unicodedata.normalize("NFKC", text)):
        scripts = {_script(c) for c in word if c.isalpha()}
        if len(scripts - {"EAST"}) > 1 or ("EAST" in scripts and scripts - {"EAST", "LATIN"}):
            return True
    return False


def skeleton(text: str) -> str:
    folded = unicodedata.normalize("NFKC", text).casefold()
    out: list[str] = []
    drop_marks = False
    for ch in unicodedata.normalize("NFD", folded):
        if is_mark(ch):
            if not (drop_marks or is_blank(ch)):
                out.append(ch)
            continue
        if ch in _SEPARATORS or ch.isspace() or is_blank(ch):
            continue
        # accents are a spelling variant on these alphabets; elsewhere a mark makes another letter
        drop_marks = ch < "\u0250" or "\u0370" <= ch < "\u0530"
        out.append(ch)
    return "".join(out).translate(_LOOKS_LIKE)


def bad_pen_name(name: str) -> str | None:
    """`name` already in NFKC. Letters of any script, digits, spaces, "_", "." and "-", starting with a letter or
    digit; two characters are enough in Chinese, Japanese and Korean, three otherwise."""
    rule = "use letters, digits, spaces, dots, hyphens or underscores, starting with a letter or digit"
    if len(name) > MAX_PEN_NAME:
        return f"a pen name has at most {MAX_PEN_NAME} characters"
    marks = 0
    for i, ch in enumerate(name):
        kind = unicodedata.category(ch)
        if is_blank(ch):
            return "a pen name cannot hold invisible characters"
        if kind[0] == "M":
            marks += 1
            if marks > _MAX_MARKS or i == 0 or name[i - 1] in _SEPARATORS:
                return rule
            continue
        marks = 0
        if not (kind[0] == "L" or kind == "Nd" or (i and ch in _SEPARATORS)):
            return rule
    short = 2 if name and all(_script(c) == "EAST" for c in name) else 3
    if len(name) < short:
        return f"a pen name has at least {short} characters"
    if mixes_scripts(name):
        return "write each word of a pen name in one alphabet"
    return None

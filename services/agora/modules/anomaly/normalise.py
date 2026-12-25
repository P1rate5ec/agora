"""Turns a member's own words into comparable words and numbers. Pure functions, no database, no model.

The word lists live in `data/vocab.json`. The web app runs the same steps in the browser for "scrambled words only"
entries (web/src/lib/anomaly/normalise.ts), so any change here needs the same change there; both are tested against
tests/anomaly/fixtures/signatures.json. Keep the regular expressions to what Python and JavaScript both understand."""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

BREAK = "|"  # end of a clause: a "not" does not reach past it
_GREEK = {"α": "alpha", "β": "beta", "γ": "gamma", "δ": "delta", "λ": "lambda", "μ": "u", "ω": "omega", "σ": "sigma", "θ": "theta"}
_DASHES = re.compile("[\u2010-\u2015\u2212]")
_MARKS = re.compile("[\u0300-\u036f]")
_GLUED = re.compile(r"\b([a-z]+)-([0-9]+[a-z]*)\b")  # hek-293t -> hek293t
_INITIAL = re.compile(r"\b([a-z])\.")  # the dot in "e. coli" does not end a clause
_NUM_DASH = re.compile(r"([0-9])-([a-z])")  # 24-hour -> 24 hour
_CLAUSE = re.compile(r"[,;:.!?()\n]")
_TOKEN = re.compile(r"[^\W_]+|\|", re.UNICODE)
_ISE = re.compile(r"([a-z]{3})is(e|ed|es|ing|ation|er|ers)\b")  # one spelling: fertiliser -> fertilizer
_VOWEL = re.compile(r"[aeiouy]")
_ASCII = re.compile(r"^[a-z]+$")
_DIGITS = re.compile(r"^[0-9]+$")
_NUMBER = r"(^|[^\w.\-])([+\-]?[0-9]+(?:\.[0-9]+)?(?:e[+\-]?[0-9]+)?)"
_MOLAR = re.compile(r"([0-9] ?)([pnu\u00b5\u03bcm]?)M\b")  # before lower-casing: 1 uM is a concentration, 1 um a length
_PREFIX = {"p": "pico", "n": "nano", "u": "micro", "\u00b5": "micro", "\u03bc": "micro", "m": "milli", "": ""}
_SPACE = re.compile(r"\s+")


@lru_cache(maxsize=1)
def vocabulary() -> dict[str, Any]:
    return json.loads((Path(__file__).parent / "data" / "vocab.json").read_text(encoding="utf-8"))


def fold(text: str) -> str:
    """Lower case, plain letters, one kind of dash, no apostrophes."""
    t = _MOLAR.sub(lambda m: f"{m[1]} {_PREFIX[m[2]]}molar", text or "")
    t = unicodedata.normalize("NFKD", t).lower()
    t = _MARKS.sub("", t)
    for a, b in _GREEK.items():
        t = t.replace(a, b)
    t = _DASHES.sub("-", t).replace("\u2019", "'").replace("n't", " not").replace("'", "")
    t = t.replace("°", " ").replace("º", " ").replace("×", "x").replace("~", " ").replace("≈", " ")
    t = re.sub(r"([0-9]),([0-9]{3})\b", r"\1\2", t)
    t = re.sub(r"\bminus ([0-9])", r"-\1", t)
    t = _ISE.sub(r"\1iz\2", t)
    return _SPACE.sub(" ", t.replace("\n", " ; ")).strip()


def stem(w: str) -> str:
    """A small suffix cutter: "increased", "increases" and "increase" become one word."""
    if len(w) <= 3 or not _ASCII.match(w):
        return w
    if w.endswith("ies") and len(w) > 4:
        w = w[:-3] + "y"
    elif w.endswith(("sses", "shes", "ches", "xes", "zes")):
        w = w[:-2]
    elif w.endswith("s") and not w.endswith(("ss", "us", "is")):
        w = w[:-1]
    for suf in ("ing", "ed"):
        rest = w[: -len(suf)]
        if w.endswith(suf) and len(rest) >= 3 and _VOWEL.search(rest):
            if len(rest) >= 4 and rest[-1] == rest[-2] and rest[-1] not in "lsz":
                rest = rest[:-1]
            elif len(rest) == 3 and re.match(r"^[^aeiou][aeiou][^aeiouwxy]$", rest):
                rest += "e"
            w = rest
            break
    if w.endswith("ly") and len(w) >= 6:
        w = w[:-2]
    for suf, least in (("escence", 3), ("escent", 3), ("ation", 4), ("ment", 4), ("iency", 4), ("ient", 4), ("ance", 5),
                       ("ence", 5), ("ant", 5), ("ent", 5), ("ion", 5), ("or", 5), ("er", 5), ("ate", 4), ("at", 4)):
        if w.endswith(suf) and len(w) - len(suf) >= least:
            w = w[: -len(suf)]
            break
    return w[:-1] if len(w) >= 5 and w.endswith("e") else w


def _raw_tokens(text: str) -> list[str]:
    t = _INITIAL.sub(r"\1", _GLUED.sub(r"\1\2", text))
    t = _NUM_DASH.sub(r"\1 \2", t)
    t = re.sub(r"([0-9])\.([0-9])", r"\1_\2", t)  # a decimal point is not the end of a clause
    return [stem(x) for x in _TOKEN.findall(_CLAUSE.sub(" | ", t).replace("_", ""))]


@dataclass(frozen=True)
class Lists:
    stop: frozenset[str]
    generic: frozenset[str]
    negation: frozenset[str]
    up: frozenset[str]
    down: frozenset[str]
    speed: frozenset[str]
    flat: frozenset[str]
    phrases: dict[tuple[str, ...], str]
    longest: int


def _key(phrase: str) -> tuple[str, ...]:
    return tuple(_raw_tokens(fold(phrase)))


@lru_cache(maxsize=1)
def lists() -> Lists:
    v = vocabulary()
    phrases: dict[tuple[str, ...], str] = {}
    for row in v["synonyms"]:
        for p in row:
            phrases.setdefault(_key(p), row[0])
    marks: dict[str, set[str]] = {}
    for name in ("up", "down", "speed", "flat_words"):
        marks[name] = set()
        for p in v[name]:
            k = _key(p)
            canon = "".join(k)
            marks[name].add(canon)
            if len(k) > 1:
                phrases.setdefault(k, canon)
    one = {n: frozenset(stem(x) for x in v[n]) for n in ("stop", "generic", "negation")}
    one["stop"] |= {stem(x) for n in ("sizes", "fractions", "numbers") for x in v[n]}
    return Lists(one["stop"], one["generic"], one["negation"], frozenset(marks["up"]), frozenset(marks["down"]),
                 frozenset(marks["speed"]), frozenset(marks["flat_words"]), phrases, max(map(len, phrases)))


def words(text: str) -> list[str]:
    """Known phrases joined to one name, in order, with clause breaks and stop words still in place."""
    toks, li, out, i = _raw_tokens(text), lists(), [], 0
    while i < len(toks):
        for n in range(min(li.longest, len(toks) - i), 0, -1):
            name = li.phrases.get(tuple(toks[i:i + n]))
            if name:
                out.append(name)
                i += n
                break
        else:
            out.append(toks[i])
            i += 1
    return out


def meaning(text: str, model_numbers: bool = False) -> tuple[list[str], int, bool]:
    """(content words, which way the text points: +1 / -1 / 0, says that nothing changed). A word after "not" is kept
    as "not_word", and "did not increase" does not point up. `model_numbers`: keep bare numbers, as in "7075 alloy"."""
    li = lists()
    out: list[str] = []
    ups = downs = 0
    flat = False
    reach = 0  # how many more content words the last "not" covers
    for t in words(text):
        if t == BREAK:
            reach = 0
        elif t in li.negation:
            reach = 2
        elif t in li.up or t in li.down:
            if reach:
                flat, reach = True, reach - 1
            elif t in li.up:
                ups += 1
            else:
                downs += 1
        elif t in li.flat:
            flat = True
        elif _DIGITS.match(t) and len(t) > 1 and model_numbers:
            out.append(f"no{t}")
        elif t in li.generic:
            flat = flat or bool(reach and t in ("chang", "effect", "differ"))
        elif t in li.stop or t in li.speed or len(t) < 2 or _DIGITS.match(t):
            continue
        else:
            word = f"not_{t}" if reach else t
            reach = max(0, reach - 1)
            if word not in out:
                out.append(word)
    return out, (1 if ups and not downs else -1 if downs and not ups else 0), flat


# ---- numbers ------------------------------------------------------------------------------------------------------

@lru_cache(maxsize=1)
def _units() -> tuple[re.Pattern[str], dict[str, tuple[str, float, float]]]:
    table: dict[str, tuple[str, float, float]] = {}
    for dim, units in vocabulary()["units"].items():
        for u, (factor, offset) in units.items():
            table.setdefault(u, (dim, factor, offset))
    names = "|".join(re.escape(u) for u in sorted(table, key=lambda x: (-len(x), x)))
    return re.compile(_NUMBER + r"( ?)(" + names + r")(?![\w/])"), table


def numbers(text: str) -> tuple[dict[str, list[float]], str]:
    """({dimension: values in one base unit}, the text without them). `text` is already folded."""
    v = vocabulary()
    pattern, table = _units()
    text = _NUM_DASH.sub(r"\1 \2", text)
    found: dict[str, list[float]] = {}
    for phrase, dim, value in v["fixed_conditions"]:
        if phrase in text:
            found.setdefault(dim, []).append(float(value))
            text = text.replace(phrase, " ")

    def take(m: re.Match[str]) -> str:
        num, gap, unit = float(m[2]), m[3], m[4]
        if not gap and len(unit) == 1 and unit not in v["attached_ok"]:
            return m[0]  # "316l" is a name, not 316 litres
        dim, factor, offset = table[unit]
        found.setdefault(dim, []).append(num * factor + offset)
        return m[1] + " "

    text = re.sub(r"([0-9]) ?- ?([0-9])", r"\1 to \2", text)
    text = re.sub(r"\bph ?(?:=|of|is|was)? ?([0-9]+(?:\.[0-9]+)?)", lambda m: _ph(found, m), text)
    text = pattern.sub(take, text)
    return found, _SPACE.sub(" ", text).strip()


def _ph(found: dict[str, list[float]], m: re.Match[str]) -> str:
    found.setdefault("ph", []).append(float(m[1]))
    return " "

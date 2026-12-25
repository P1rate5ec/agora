"""Patterns other teams run on their own agent's answers, so they must be safe by construction: no regular expressions.

A pattern is ordinary text, matched anywhere in one line without regard to capitals, with three special signs:
`*` any run of characters (or none), `?` any one character, `#` any one digit. A backslash makes the next sign ordinary.

`matches` runs the pattern as a bit-parallel automaton: one fixed step per character of the text, whatever the pattern,
so there is nothing to backtrack into. The web app does the same in web/src/lib/nearmiss/patterns.ts."""
from __future__ import annotations

ANY, DIGIT = 0, 1
MIN_ORDINARY = 3  # a pattern of only wildcards would fail every answer


def parse(pattern: str) -> tuple[list[int | str], set[int]]:
    """(signs, positions after which any run may follow). A sign is a character, ANY or DIGIT."""
    signs: list[int | str] = []
    runs: set[int] = set()
    chars = iter(pattern.lower())
    for ch in chars:
        if ch == "*":
            runs.add(len(signs))
        elif ch == "\\":
            signs.append(next(chars, "\\"))
        else:
            signs.append({"?": ANY, "#": DIGIT}.get(ch, ch))
    return signs, runs


def is_usable(pattern: str) -> bool:
    signs, _ = parse(pattern)
    return "\n" not in signs and sum(isinstance(s, str) and not s.isspace() for s in signs) >= MIN_ORDINARY


def matches(pattern: str, text: str) -> bool:
    signs, runs = parse(pattern)
    if not signs:
        return False
    # bit i = "the first i+1 signs match a stretch of the line ending here"
    anywhere = sum(1 << i for i, s in enumerate(signs) if s == ANY)
    digit = anywhere | sum(1 << i for i, s in enumerate(signs) if s == DIGIT)
    exact: dict[str, int] = {}
    for i, s in enumerate(signs):
        if isinstance(s, str):
            exact[s] = exact.get(s, 0) | 1 << i
    stay = sum(1 << (i - 1) for i in runs if 0 < i < len(signs))
    done, state = 1 << (len(signs) - 1), 0
    for ch in text.lower():
        if ch == "\n":
            state = 0
            continue
        fits = (digit if "0" <= ch <= "9" else anywhere) | exact.get(ch, 0)
        state = (((state << 1) | 1) & fits) | (state & stay)
        if state & done:
            return True
    return False

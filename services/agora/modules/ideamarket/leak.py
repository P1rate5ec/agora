"""Does a public text (title, teaser, fields, note) give away words of the sealed idea? A plain copy check, no AI: runs
of the same consecutive words, or of the same characters for text written without spaces."""
from __future__ import annotations

import re

RUN_WORDS = 8
RUN_CHARS = 32
_WORD = re.compile(r"\w+")


def _runs(items: list[str], n: int) -> set[tuple[str, ...]]:
    return {tuple(items[i:i + n]) for i in range(len(items) - n + 1)}


def copied(public: str, secret: str) -> str | None:
    """The first copied passage (only ever shown to the idea's owner), or None."""
    pub, sec = _WORD.findall(public.lower()), _WORD.findall(secret.lower())
    # a very short idea is given away by fewer words
    n = min(RUN_WORDS, max(4, len(sec) - 1))
    if len(sec) >= 4:
        known = _runs(sec, n)
        for i in range(len(pub) - n + 1):
            if tuple(pub[i:i + n]) in known:
                return " ".join(pub[i:i + n])
    a, b = "".join(pub), "".join(sec)
    known_chars = {b[i:i + RUN_CHARS] for i in range(len(b) - RUN_CHARS + 1)}
    for i in range(len(a) - RUN_CHARS + 1):
        if a[i:i + RUN_CHARS] in known_chars:
            return a[i:i + RUN_CHARS]
    return None

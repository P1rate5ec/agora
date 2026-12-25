"""Who really wrote an answer, and which source marks a reader may see in it.

An answer that started from an AI draft, or from an answer the AI gave, is never called the author's own: sent
unchanged it is "approved", edited it is "assisted". The screen says when an answer started from the draft; the
comparison here catches the rest, for example a draft that was copied and pasted."""
from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any

from .models import DeskQuestion

AI_ANSWERS = ("desk", "approved", "assisted")  # `answered_by` of every answer with AI in it
RUN = 8  # words in a row that two people do not write by chance
_MARK = re.compile(r"\s*\[(?:A|N\d+)(?:\s*[,;]\s*(?:A|N\d+))*\]")


def clean_marks(text: str, keep: set[str]) -> str:
    """Take out the [N1] marks of sources outside `keep`: a mark that leads nowhere tells a reader there is a note
    they may not see."""
    def left(m: re.Match[str]) -> str:
        refs = [r for r in re.findall(r"A|N\d+", m.group(0)) if r in keep]
        return f" [{', '.join(refs)}]" if refs else ""

    return _MARK.sub(left, text).strip()


def words(text: str) -> list[str]:
    return re.findall(r"\w+", clean_marks(text, set()).lower())


def _shares_text(a: list[str], b: list[str]) -> bool:
    if not a or not b:
        return False
    m = SequenceMatcher(None, a, b, autojunk=False)
    return m.find_longest_match().size >= RUN or (min(len(a), len(b)) >= 4 and m.ratio() >= 0.5)


def written_by(q: DeskQuestion, text: str, from_draft: bool) -> str:
    """`answered_by` for an answer a person sends: author | assisted | approved. Call before the question changes."""
    new = words(text)
    old = [q.draft_answer] if q.draft_answer else []
    if q.answered_by in AI_ANSWERS and q.answer:
        old.append(q.answer)
    for source in old:
        if new == words(source):
            return "approved" if q.answered_by != "assisted" else "assisted"
    return "assisted" if (from_draft and old) or any(_shares_text(new, words(s)) for s in old) else "author"


def public_refs(citations: list[dict[str, Any]] | None) -> set[str]:
    return {str(c.get("ref")) for c in citations or [] if c.get("quotable")}

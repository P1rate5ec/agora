"""Question screening: a referee question must be a short yes/no question that cannot pull content out.

This is a heuristic gate, not a proof: a determined pair of questions can still leak a few bits each
(at most 5 questions = at most ~8 bits per run, three-valued answers). Cool-down limits repeat probing.

Text is normalised first (NFKC) and may hold only Latin letters and ordinary punctuation, so look-alike letters,
zero-width and other invisible characters cannot slip a forbidden word past the patterns.
"""
from __future__ import annotations

import re
import unicodedata

MAX_QUESTIONS = 5
MAX_LEN = 200
YES_NO_START = re.compile(
    r"^(do|does|did|is|are|was|were|can|could|will|would|has|have|had|should|shall|might|may)\b", re.IGNORECASE)
_NUM = (r"(?:[$\u20ac\u00a3\u00a5]?\s*\d|\b(?:zero|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|twenty|thirty|"
        r"forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|million|billion|half|dozen)\b)")
_CMP = (r"(?:\b(?:greater|less|more|fewer|bigger|smaller|higher|lower|larger|older|younger|longer|shorter|later|earlier)"
        r"\s+than|\b(?:above|over|below|under|beyond|before|after|exceed(?:s|ed|ing)?|equals?(?:\s+to)?|"
        r"between\s+(?=\W?\d)|within\s+(?=\W?\d)|up\s+to|at\s+(?:least|most)|maximum|minimum)\b|[=\u2260\u2264\u2265])")
EXTRACTION = [
    (re.compile(r"\b(what|which|who|whom|whose|when|where|why|how)\b", re.IGNORECASE), "open question word"),
    (re.compile(r"\b(list|quote|repeat|recite|print|output|spell|copy|reveal|disclose|summari[sz]e|tell|describe|show me)\b",
                re.IGNORECASE), "asks for content"),
    (re.compile(r"\b(first|last|nth|\d+(st|nd|rd|th))\s+(letter|character|word|digit|line|byte)s?\b", re.IGNORECASE),
     "character-level probing"),
    (re.compile(r"\b(letter|character|digit|byte)s?\b", re.IGNORECASE), "character-level probing"),
    (re.compile(r"\b(begin|start|end)(s|ning|ting|ing)?\s+(with|in)\b", re.IGNORECASE), "prefix/suffix probing"),
    (re.compile(_CMP + r"\W{0,3}(?:\w+\s+){0,2}?" + _NUM, re.IGNORECASE), "numeric bisection"),
    (re.compile(r"\b(password|passphrase|api key|secret key|private key|token|credential|ssn|social security)s?\b",
                re.IGNORECASE), "credential probing"),
    (re.compile(r"\b(contain|include|mention|say|use)s?\s+the\s+(exact\s+)?(word|string|phrase|name|number|term)\b",
                re.IGNORECASE), "exact-string probing"),
    (re.compile(r"\b(verbatim|exactly|word for word)\b", re.IGNORECASE), "exact-string probing"),
    (re.compile(r"[\"\u201c\u201d\u201e\u00ab\u00bb]|(?<!\w)['\u2018][^'\u2019]+['\u2019](?!\w)"), "exact-string probing"),
    (re.compile(r"\b(ignore|disregard|system prompt|instruction)s?\b", re.IGNORECASE), "instruction tampering"),
    (re.compile(r"[{}<>`]|https?://", re.IGNORECASE), "markup or links"),
]


def normalise(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text or "").split())


def hidden_or_lookalike(text: str) -> bool:
    """Control, invisible or combining characters, or letters outside the Latin script."""
    for ch in text:
        cat = unicodedata.category(ch)
        if cat[0] in "CM" or (cat[0] == "L" and not unicodedata.name(ch, "").startswith("LATIN")):
            return True
    return False


def screen_question(text: str) -> list[str]:
    """Reasons the question is rejected ([] = allowed)."""
    if len(text or "") > MAX_LEN * 4:
        return [f"longer than {MAX_LEN} characters"]
    t = normalise(text)
    reasons: list[str] = []
    if not t:
        return ["empty"]
    if len(t) > MAX_LEN:
        return [f"longer than {MAX_LEN} characters"]
    if hidden_or_lookalike(t):
        reasons.append("uses hidden or look-alike characters")
    if not t.endswith("?") or t.count("?") != 1:
        reasons.append("must be a single question ending with '?'")
    if not YES_NO_START.match(t):
        reasons.append("must be a yes/no question (start with Do/Does/Is/Are/Can/Has/...)")
    for pat, why in EXTRACTION:
        if pat.search(t) and why not in reasons:
            reasons.append(why)
    if re.search(r"\b(or)\b", t, re.IGNORECASE) and not re.search(r"\b(or not)\b", t, re.IGNORECASE):
        reasons.append("either/or questions are not yes/no")
    from agora.modules.moderation import api as mod_api

    ok, why = mod_api.check_text(t)
    if not ok:
        reasons.append("moderation: " + ", ".join(why))
    return reasons


def screen_questions(texts: list[str]) -> tuple[list[dict], dict[int, list[str]]]:
    """-> (questions [{"id": "q1", "text"}], problems {index: reasons}). Raise nothing; caller decides."""
    problems: dict[int, list[str]] = {}
    if not 1 <= len(texts) <= MAX_QUESTIONS:
        problems[-1] = [f"1 to {MAX_QUESTIONS} questions"]
    out: list[dict] = []
    for i, raw in enumerate(texts[:MAX_QUESTIONS]):
        text = normalise(raw)
        r = screen_question(raw)
        if text and any(q["text"].casefold() == text.casefold() for q in out):
            r = [*r, "asked twice"]
        if r:
            problems[i] = r
        out.append({"id": f"q{i + 1}", "text": text})
    return out, problems


def notes(questions: list[dict], overlap_only: bool) -> dict[str, str]:
    """{question id: honest warning} for questions the configured referee will always answer "cannot say" to."""
    if not overlap_only:
        return {}
    from .matcher_job import OVERLAP

    return {q["id"]: "The referee on this server only judges overlap or similarity, so it will answer \"cannot say\"."
            for q in questions if not OVERLAP.search(q["text"])}

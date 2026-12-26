"""Conservative content filter.

`check_text(text) -> (allowed, reasons)`. Rules (each yields a reason code):
- `wordlist:<entry>`  whole-phrase match from wordlist.txt (+ optional extra file via AGORA_MODERATION_WORDLIST), in any
  script. Look-alike letters, invisible characters and full-width forms do not hide an entry; for entries of two or more
  words accents and digits inside words do not either (textfold.py says why single words are matched more strictly)
- `spam:repeated_links`  4+ links, or the same link 2+ times in one message
- `spam:repeated_text`  one token repeated 12+ times in a row-ish (flooding), or, in scripts written without spaces, one
  phrase of 4 to 40 characters repeated 12+ times without a break (laughter such as one repeated letter is not flooding)
- `contact_harvesting`  asking to move to another platform AND sharing a contact (email/phone/handle), or 2+ distinct
  contact items. A single email or phone number alone is allowed (people legitimately share them).
- `classifier:<label>`  only if a classifier hook is registered with `set_classifier` (OFF by default)

It is a tripwire, not a judge: callers either refuse the text (own features) or open a moderation-queue item
(chat/feed webhooks). Text is never logged or stored here.
"""
from __future__ import annotations

import logging
import os
import re
from collections import Counter
from collections.abc import Callable
from pathlib import Path

from . import textfold

log = logging.getLogger("agora.moderation")
_WORDLIST = Path(__file__).with_name("wordlist.txt")
_URL = re.compile(r"(?:https?://|www\.)[^\s<>()]+", re.IGNORECASE)
_EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE = re.compile(r"(?<!\w)\+?\d[\d\s().-]{8,}\d(?!\w)")
# Handles on other platforms are a-z by their own rules. The end check keeps a mention of a name with other letters
# ("@Andr\u00e9a") from counting as the handle "@Andr".
_HANDLE = re.compile(r"(?<![\w@])@[A-Za-z0-9_.]{4,}(?![\w@])")
# "signal" is an everyday word in research: only its use as a messenger counts.
_MOVE = re.compile(r"\b(whatsapp|telegram|(?:on|via|over|sur|my) signal|signal(?= ?:| app\b| me\b)|wechat|snapchat|kik|dm me|text me|call me"
                   r"|message me on|add me on)\b", re.IGNORECASE)
# The same messengers as they are written in other scripts. Only counts together with a contact, like _MOVE.
_MOVE_OTHER = re.compile(
    r"(?<!\w)(?:\u0432[\u0430\u043e]\u0442\u0441\u0430\u043f+|\u0442\u0435\u043b\u0435\u0433\u0440\u0430\u043c(?!\u043c)|\u0432\u0430\u0439\u0431\u0435\u0440)"  # Russian: vatsap, telegram, viber
    r"|\u0648\u0627\u062a\u0633 ?\u0627\u0628|\u062a[\u064a]?\u0644[\u064a]?[\u063a\u062c]\u0631\u0627\u0645"  # Arabic: WhatsApp, Telegram
    r"|\u05d5\u05d5\u05d0\u05d8\u05e1\u05d0\u05e4|\u05d8\u05dc\u05d2\u05e8\u05dd"  # Hebrew
    r"|\u0935\u094d\u0939\u093e\u091f\u094d\u0938|\u091f\u0947\u0932\u0940\u0917\u094d\u0930\u093e\u092e"  # Hindi
    r"|\u5fae\u4fe1(?!\u516c\u4f17)|\u30c6\u30ec\u30b0\u30e9\u30e0|\u30ef\u30c4\u30a2\u30c3\u30d7"  # Chinese (not "public account"), Japanese
    r"|\ud154\ub808\uadf8\ub7a8|\uc653\uce20\uc571|\uce74\uce74\uc624\ud1a1")  # Korean
_LINK_TAIL = ".,;:!?\u3002\uff0c\u3001\uff1b\uff1a\uff01\uff1f\u060c\u061b\u061f\u0964\u00bb\u201d\u2019\u300d\u300f"
_FLOOD = re.compile(r"(\S{4,40}?)\1{11}")

Classifier = Callable[[str], list[str]]
_classifier: Classifier | None = None
# (entry as listed, plain form, loose form for entries of two or more words)
_phrases: list[tuple[str, str, str | None]] | None = None


def set_classifier(fn: Classifier | None) -> None:
    """Hook for an ML/LLM classifier: `fn(text) -> list of labels` (empty = fine). Off unless set."""
    global _classifier
    _classifier = fn


def _load_words(path: Path) -> list[str]:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    return [ln.strip().lower() for ln in lines if ln.strip() and not ln.lstrip().startswith("#")]


def _entries() -> list[tuple[str, str, str | None]]:
    global _phrases
    if _phrases is None:
        words = _load_words(_WORDLIST)
        extra = os.environ.get("AGORA_MODERATION_WORDLIST")
        if extra:
            words += _load_words(Path(extra))
        _phrases = [(w, textfold.plain(w), textfold.no_accents(textfold.plain(w)) if len(w.split()) > 1 else None)
                    for w in words]
    return _phrases


def reload_wordlist() -> None:
    global _phrases
    _phrases = None


def _listed(plain: str, latin: str) -> list[str]:
    loose = textfold.loose(latin)
    views = (plain,) if latin == plain else (plain, latin)
    return [word for word, exact, phrase in _entries()
            if any(textfold.contains(v, exact) for v in views)
            or (phrase is not None and any(textfold.contains(v, phrase, joined=True) for v in loose))]


def _flooded(plain: str) -> bool:
    tokens = plain.split()
    if len(tokens) >= 12:
        counts = Counter(tokens)
        if max(counts.values()) >= 12 and len(counts) <= len(tokens) // 4:
            return True
    if not any(textfold.unspaced(c) for c in plain):
        return False
    return any(len(set(m.group(1))) > 2 and any(textfold.unspaced(c) for c in m.group(1)) for m in _FLOOD.finditer(plain))


_WHY = {"wordlist": "it has a word or phrase that is not allowed here", "spam:repeated_links": "it has too many links, or the same link twice",
        "spam:repeated_text": "it repeats the same text", "contact_harvesting": "it asks people to write to an e-mail address, phone number or account outside Agora",
        "classifier": "it looks harmful"}


def plain_reasons(reasons: list[str]) -> str:
    """The filter's reasons as words for the person who wrote the text."""
    return "; ".join(dict.fromkeys(_WHY.get(r) or _WHY.get(r.split(":")[0]) or r.replace("_", " ") for r in reasons))


def check_text(text: str) -> tuple[bool, list[str]]:
    reasons: list[str] = []
    if not text or not text.strip():
        return True, reasons
    text = text[:20000]
    seen = textfold.visible(text)
    plain = textfold.plain(text)
    latin = textfold.lookalike(plain)
    reasons += [f"wordlist:{word}" for word in _listed(plain, latin)]
    links = [u.lower().rstrip(_LINK_TAIL) for u in _URL.findall(seen)]
    if len(links) >= 4 or len(links) != len(set(links)):
        reasons.append("spam:repeated_links")
    if _flooded(plain):
        reasons.append("spam:repeated_text")
    # The phone pattern reads the text as written: superscripts and fractions must not turn into digits.
    contacts = {k for k, p, t in (("email", _EMAIL, seen), ("phone", _PHONE, text), ("handle", _HANDLE, seen)) if p.search(t)}
    if (contacts and (_MOVE.search(latin) or _MOVE_OTHER.search(plain))) or len(contacts) >= 2:
        reasons.append("contact_harvesting")
    if _classifier is not None:
        try:
            reasons += [f"classifier:{label}" for label in _classifier(text)]
        except Exception:  # noqa: BLE001 - a broken classifier must never block users
            log.warning("moderation classifier failed")
    return (not reasons), reasons

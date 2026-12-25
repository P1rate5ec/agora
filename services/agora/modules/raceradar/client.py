"""Reference fingerprinting code, run on the group's own device (the web app does the same in the browser,
web/src/lib/raceradar/fingerprint.ts). Draft text never leaves the device: only SHA-256 hashes of its words and of
neighbouring word pairs are sent, and Agora stores keyed versions of those (keyed.py)."""
from __future__ import annotations

import hashlib
import itertools

from agora.core.embeddings import tokenize

MIN_WORD = 3


def keyword_hash(token: str) -> str:
    return hashlib.sha256(("raceradar:" + token.lower()).encode()).hexdigest()


def phrase_hash(a: str, b: str) -> str:
    return hashlib.sha256(f"raceradar:2:{a.lower()} {b.lower()}".encode()).hexdigest()


def words(text: str) -> list[str]:
    return [t for t in tokenize(text) if len(t) >= MIN_WORD]


def keyword_hashes(*texts: str) -> list[str]:
    return sorted({keyword_hash(t) for text in texts for t in words(text)})


def phrase_hashes(*texts: str) -> list[str]:
    return sorted({phrase_hash(a, b) for text in texts for a, b in itertools.pairwise(words(text))})


def fingerprint(*texts: str) -> dict:
    """{"keyword_hashes": [...], "phrase_hashes": [...]} for a private draft (title, abstract, keywords, ...)."""
    return {"keyword_hashes": keyword_hashes(*texts), "phrase_hashes": phrase_hashes(*texts)}

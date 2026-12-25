"""Everything that compares text vectors: which of them may be compared, and what counts as no evidence.

- A stored vector is only comparable with vectors made in the same way. `Fingerprint.index_version` holds
  `index_version()`: INDEX_VERSION (how matching builds a fingerprint) together with the active embedder and its word
  rules (`embeddings.signature`). Every query here asks for one version, so vectors made before and after an upgrade
  or a change of model never meet. Rows of another version are out of text matching until they are rebuilt: a member's
  own when they need it (`fingerprint.current`), all others by the job `matching.reindex_stale`.
- A text with fewer than MIN_WORDS different words says too little: no vector is stored for it, and its similarity to
  anything is 0, "unknown", never a match.
"""
from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Sequence
from typing import Any

from sqlalchemy.orm import Session

from agora.core import embeddings
from agora.core.db import cosine
from agora.core.db import nearest as db_nearest

from .models import Fingerprint

INDEX_VERSION = 6
# 2: audit N4 (no private fields, public_vector); 3: own author key left out of coauthors;
# 4: unverified works feed the vector only (no co-authors, topics, fields or keywords from them).
# 5: the network ranker is the default, so co-authors come from every verified work.
# 6: words of every script; the text holds what a member wrote, without field names, goals or language codes.

MIN_WORDS = 3

# profile.api.public_profile_text writes "<field name>: <values>" on one line per field.
_FIELD_NAME = re.compile(r"^(?:bio|fields|methods|topics|career stage|goals|open questions|languages): ", re.MULTILINE)


def index_version() -> int:
    """The version a fingerprint made now gets."""
    made_with = f"{embeddings.signature()}/{embeddings.WORD_RULES}"
    return INDEX_VERSION * 1_000_000 + int.from_bytes(hashlib.blake2b(made_with.encode(), digest_size=4).digest(), "big") % 1_000_000


def without_field_names(text: str) -> str:
    """Two profiles must not look alike because both have a "bio:" and a "methods:" line."""
    return _FIELD_NAME.sub("", text)


def says_enough(text: str) -> bool:
    return len(set(embeddings.content_words(text))) >= MIN_WORDS


def own_vector(fp: Fingerprint) -> list[float] | None:
    """What `fp`'s owner is matched with: their private imports count here, and only here."""
    return getattr(fp, "own_vector", None) or fp.vector


def _cosine(vec: Sequence[float] | None, a: Fingerprint, b: Fingerprint) -> float:
    if not vec or not b.vector or (getattr(a, "index_version", 0) or 0) != (getattr(b, "index_version", 0) or 0):
        return 0.0
    return cosine(vec, b.vector)


def pair_cosine(a: Fingerprint, b: Fingerprint) -> float:
    """Raw cosine of two members' text; 0.0 when either has no vector or they were made in different ways. Safe for
    anyone to be ranked by: private imports are in neither side."""
    return _cosine(a.vector, a, b)


def viewer_cosine(viewer: Fingerprint, other: Fingerprint) -> float:
    """The same for a list shown to `viewer` alone."""
    return _cosine(own_vector(viewer), viewer, other)


def nearest(db: Session, vector: Sequence[float], k: int, version: int, where: Sequence[Any] = (),
            column: Any = Fingerprint.vector) -> list[tuple[Fingerprint, float]]:
    """The k fingerprints of this version nearest to `vector`, best first. A vector of zeros is near nobody."""
    if not any(vector):
        return []
    rows = db_nearest(db, Fingerprint, column, vector, k=k, where=[Fingerprint.index_version == version, *where])
    return [(fp, sim if math.isfinite(sim) else 0.0) for fp, sim in rows]

"""Stored post and dead-end vectors: none for a text without words, and rebuilt when the word rules or the model
change (`embed_sig` says how each was made)."""
from __future__ import annotations

from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session
from sqlalchemy.sql import ColumnElement

from agora.core.embeddings import embed_one, signature

from .models import FeedDeadEnd, FeedPost

CONTENT_AUDIENCES = ("public", "unlisted")  # followers-only and direct posts are never turned into a vector
BATCH = 100


def vector_of(text: str) -> list[float] | None:
    """The text's vector, or None when it holds no word (emoji only): a zero vector has no direction, and the
    database's cosine with one is not a number."""
    vec = embed_one(text)
    return vec if any(vec) else None


def made_now(model: Any) -> ColumnElement[bool]:
    """WHERE clause: rows whose vector was made as new ones are. Any other is not comparable until the job rebuilds it."""
    return model.embed_sig == signature()


def dead_end_text(row: FeedDeadEnd) -> str:
    return f"{row.title}\n{row.body}\n{' '.join(row.methods or [])}"


def _rebuild(row: Any, text: str, sig: str) -> None:
    # Vectors from before `embed_sig` came from the word-hashing embedder, where plain ASCII text gives the same words
    # as then, so under it a real one is only marked.
    if not (row.embed_sig is None and sig.startswith("HashingEmbedder:") and text.isascii() and any(row.embedding)):
        row.embedding = vector_of(text)
    row.embed_sig = sig


def reembed_stale(db: Session, limit: int = BATCH) -> dict[str, int]:
    """Job: a small batch of vectors made in another way than new ones are."""
    from agora.jobs import each_item

    sig = signature()
    checked = 0
    for model in (FeedPost, FeedDeadEnd):
        rows = db.scalars(select(model).where(
            model.embedding.is_not(None), or_(model.embed_sig.is_(None), model.embed_sig != sig))
            .limit(limit - checked)).all() if checked < limit else []
        for row in rows:
            with each_item(db, "feed.reembed_stale"):
                if model is FeedPost and row.visibility not in CONTENT_AUDIENCES:
                    row.embedding = None
                else:
                    _rebuild(row, row.text if model is FeedPost else dead_end_text(row), sig)
                db.flush()
        checked += len(rows)
    return {"checked": checked}

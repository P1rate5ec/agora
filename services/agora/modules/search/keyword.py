"""Keyword matching and ranking inside the database, the same way for every language.

A row matches when EVERY word of the query is found in its searched text, in any order. "Found" means part of the
text ignoring case and accents, or, on Postgres with pg_trgm, close enough to a word of it to be a typo. Rows are
ranked by full-text search with the 'simple' configuration (no language-specific stemming), the title weighted up.

What the database has decides what is used (checked per session, never assumed):
- Postgres after the search migration: `agora_fold` (lower case, accents removed when unaccent is there), trigram
  indexes and typo matching when pg_trgm is there.
- Postgres without it: lower case only, no typo matching.
- SQLite (tests, small development stacks): `agora_fold` is registered from Python; no typo matching.

The document expressions below are what the indexes are built on: change them together with the migration.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Text, and_, case, cast, func, literal, literal_column, or_, select, text
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from .text import FUZZY_MIN_LEN, fold, like_pattern, query_words, word_list

# pg_trgm's default (0.6) misses two swapped letters ("protien"); below 0.45 unrelated words start to match.
TYPO_THRESHOLD = 0.45
_INFO = "search_keyword_backend"
_ESCAPED = re.compile(r"\\u([0-9a-fA-F]{4})")


@dataclass(frozen=True)
class Backend:
    postgres: bool
    fold_fn: bool  # the SQL function agora_fold exists
    trgm: bool  # typo matching is available


def _sqlite_fold(value: Any) -> str:
    """JSON columns are stored with \\uXXXX escapes in SQLite: read them back before folding."""
    return fold(_ESCAPED.sub(lambda m: chr(int(m.group(1), 16)), str(value or "")))


def backend(db: Session) -> Backend:
    conn = db.connection()
    if conn.dialect.name != "postgresql":
        fairy = conn.connection
        if not fairy.info.get(_INFO):  # once per database connection
            fairy.dbapi_connection.create_function("agora_fold", 1, _sqlite_fold, deterministic=True)
            fairy.info[_INFO] = True
        return Backend(postgres=False, fold_fn=True, trgm=False)
    found = db.info.get(_INFO)
    if found is None:
        row = db.execute(text("SELECT to_regprocedure('agora_fold(text)') IS NOT NULL, "
                              "EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'pg_trgm')")).one()
        found = db.info[_INFO] = Backend(postgres=True, fold_fn=bool(row[0]), trgm=bool(row[1]))
    if found.trgm:  # for this transaction only
        db.execute(select(func.set_config("pg_trgm.word_similarity_threshold", str(TYPO_THRESHOLD), True)))
    return found


# ---------------------------------------------------------------- searched text
def joined(*cols: Any) -> ColumnElement[str]:
    """The columns as one text, spelled exactly like the index expressions (constants inline, not parameters)."""
    empty, space = literal_column("''"), literal_column("' '")
    out: Any = None
    for col in cols:
        part = func.coalesce(col, empty, type_=Text)
        out = part if out is None else out.op("||", return_type=Text)(space).op("||", return_type=Text)(part)
    return out


def as_text(col: Any) -> ColumnElement[str]:
    return cast(col, Text)


# ---------------------------------------------------------------- query
class Query:
    """One member query prepared for this database."""

    def __init__(self, db: Session, q: str) -> None:
        self.backend = backend(db)
        self.words = self._fold_words(db, query_words(q))
        self.phrase = " ".join(self.words)

    def _fold_words(self, db: Session, raw: list[str]) -> list[str]:
        """The words as the database folds them. A word is never folded away to nothing: that would match every row."""
        if not self.backend.fold_fn:
            return [w.lower() for w in raw]
        row = db.execute(select(*(func.agora_fold(literal(w, Text)).label(f"w{i}") for i, w in enumerate(raw)))).one()
        return [str(folded or "").strip() or w.lower() for folded, w in zip(row, raw, strict=True)]

    def folded(self, expr: Any) -> ColumnElement[str]:
        return (func.agora_fold if self.backend.fold_fn else func.lower)(expr, type_=Text)

    def matches(self, doc: Any) -> ColumnElement[bool]:
        """Every word of the query is in `doc` (substring, or a likely typo of one of its words)."""
        folded = self.folded(doc)
        conds = []
        for w in self.words:
            cond = folded.like(like_pattern(w), escape="\\")
            if self.backend.trgm and len(w) >= FUZZY_MIN_LEN and w.isalpha():  # no typo guessing on codes or numbers
                cond = or_(cond, folded.op("%>", is_comparison=True)(w))
            conds.append(cond)
        return and_(*conds)

    def rank(self, title: Any, doc: Any) -> ColumnElement[float]:
        """Higher is better: the words in the title first, then full-text rank over the whole text."""
        head = self.folded(title)
        hits = [case((head.like(like_pattern(w), escape="\\"), 1.0), else_=0.0) for w in self.words]
        score: Any = case((head.like(like_pattern(self.phrase), escape="\\"), 2.0), else_=0.0)
        for h in hits:
            score = score + h
        if not self.backend.postgres:
            return score
        simple = literal_column("'simple'")
        tokens = [t for w in self.words for t in word_list(w.replace("_", " "))]
        if tokens:
            vector = func.setweight(func.to_tsvector(simple, head), literal_column("'A'")).op("||")(
                func.to_tsvector(simple, self.folded(doc)))
            score = score + func.ts_rank(vector, func.to_tsquery(simple, " & ".join(f"{t}:*" for t in tokens)))
        if self.backend.trgm:
            score = score + func.word_similarity(self.phrase, head)
        return score

"""Both-direction scoring for the network ranker: OFF unless `AGORA_MATCHING_MUTUAL=on` (network mode only).

A suggestion is an invitation to write to someone, so it should also make sense from the other side. The network
ranker orders people by how good they look to the viewer. Here the first `HEAD` people of each shelf are
re-ordered with the other person's view mixed in (their weight is `W_THEIRS`; the viewer's own order still leads):

- Text shelf: is the viewer among the other person's `K_NEAREST` nearest members, and how high? One vector query
  per person looked at (at most `HEAD`).
- Network shelf: what share of the other person's whole co-author weight does the viewer account for? Someone who
  shares a co-author with nearly every member (a hub) is not specially close to this viewer. Needs the co-author
  index (`AGORA_MATCHING_COAUTHOR_INDEX=on`); without it the network shelf keeps its order.

Cost: the text view is one scan of all members per person looked at. `AGORA_MATCHING_VECTOR_INDEX=on` asks for all of
them in one query through a vector index (migration c4e8a2d7f9b1, Postgres only): roughly 30 times faster at 20,000
members, with answers that are approximate (docs/matching-redesign.md). Without the index the same query is exact.

Nobody is removed and nobody new is added: only the order of people already near the top changes. Nothing is
stored. Privacy: the other person's view is used for order only and is never shown or returned; the people
re-ordered through co-authors are the ones the ranker already allowed on the network shelf (known author identity,
visible profile).

Measured 2026-12-13 on the offline model of this ranker (docs/matching-redesign.md): recall@10 0.296 -> 0.304
(+0.008 [-0.005, +0.019], not a significant gain), people never shown to anyone 6.0% -> 2.9%, most-shown person
53 -> 38 lists.
"""
from __future__ import annotations

import os

from sqlalchemy import Float, select, text
from sqlalchemy.orm import Session

from agora.core import db as coredb

from . import coauthor_index, textsim
from .models import Fingerprint

MUTUAL_ENV = "AGORA_MATCHING_MUTUAL"
VECTOR_INDEX_ENV = "AGORA_MATCHING_VECTOR_INDEX"
EF_SEARCH = 100  # how widely the vector index looks (pgvector's default, 40, is less than K_NEAREST)
HEAD = 30  # people per shelf whose order may change
K_NEAREST = 50  # how far down the other person's own nearest list the viewer still counts
W_THEIRS = 0.5  # weight of the other person's view next to the viewer's own order


def enabled() -> bool:
    return os.environ.get(MUTUAL_ENV, "off").strip().lower() in {"on", "1", "true", "yes"}


def vector_index_enabled() -> bool:
    return os.environ.get(VECTOR_INDEX_ENV, "off").strip().lower() in {"on", "1", "true", "yes"}


def _reorder(shelf: list[str], theirs: dict[str, float]) -> list[str]:
    """Re-order the head of `shelf`: own position (1 = first, falling to 0) plus W_THEIRS * their view (0..1)."""
    head = shelf[:HEAD]
    if len(head) < 2:
        return shelf
    own = {uid: 1.0 - i / len(head) for i, uid in enumerate(head)}
    head = sorted(head, key=lambda u: (-(own[u] + W_THEIRS * theirs.get(u, 0.0)), u))
    return head + shelf[HEAD:]


def _rank_scores(values: dict[str, float]) -> dict[str, float]:
    """Each value as its rank among the others, 1 = largest, falling evenly to just above 0."""
    order = sorted(values, key=lambda u: (-values[u], u))
    return {uid: 1.0 - i / len(order) for i, uid in enumerate(order)}


def _nearest_ids(db: Session, person: Fingerprint) -> list[str]:
    """Ids of the K_NEAREST members nearest to `person`, best first. On Postgres with pgvector only the ids are
    read (the rows and their vectors are not needed here); elsewhere `agora.core.db.nearest` does the work."""
    if db.get_bind().dialect.name == "postgresql" and coredb.PGVECTOR:
        dist = Fingerprint.vector.op("<=>", return_type=Float())(list(map(float, person.vector or [])))
        return list(db.execute(select(Fingerprint.user_id).where(
            Fingerprint.vector.is_not(None), Fingerprint.index_version == person.index_version,
            Fingerprint.user_id != person.user_id).order_by(dist).limit(K_NEAREST)).scalars())
    near = textsim.nearest(db, person.vector or [], k=K_NEAREST, version=person.index_version,
                           where=[Fingerprint.user_id != person.user_id])
    return [row.user_id for row, _ in near]


def _nearest_ids_by_index(db: Session, user_ids: list[str]) -> dict[str, list[str]]:
    """`_nearest_ids` for many people in one query that can use the vector index. The index is on the expression
    `vector::halfvec(dim)`, so the query must spell it the same way; no other query does, so no other list changes."""
    dim = int(Fingerprint.vector.type.dim)
    db.execute(text(f"SET LOCAL hnsw.ef_search = {EF_SEARCH}"))
    rows = db.execute(text(
        f"SELECT h.user_id, near.ids FROM matching_fingerprints h, LATERAL (SELECT array_agg(x.user_id) AS ids FROM ("
        f"SELECT f.user_id FROM matching_fingerprints f WHERE f.vector IS NOT NULL "
        f"AND f.index_version = h.index_version "
        f"ORDER BY f.vector::halfvec({dim}) <=> h.vector::halfvec({dim}) LIMIT {K_NEAREST + 1}) x) near "
        f"WHERE h.user_id = ANY(:ids) AND h.vector IS NOT NULL"), {"ids": user_ids})
    return {uid: [i for i in ids or [] if i != uid][:K_NEAREST] for uid, ids in rows}


def text_view(db: Session, viewer_id: str, others: dict[str, Fingerprint]) -> dict[str, float]:
    """For each person: where the viewer stands among that person's K_NEAREST nearest members (1 = nearest, 0 =
    not among them)."""
    out: dict[str, float] = {}
    batch: dict[str, list[str]] | None = None
    if vector_index_enabled() and coredb.PGVECTOR and db.get_bind().dialect.name == "postgresql":
        batch = _nearest_ids_by_index(db, sorted(others))
    for uid, fp in others.items():
        if not fp.vector:
            continue
        ids = _nearest_ids(db, fp) if batch is None else batch.get(uid, [])
        if viewer_id in ids:
            out[uid] = 1.0 - ids.index(viewer_id) / K_NEAREST
    return out


def network_view(db: Session, aa: dict[str, float], head: list[str]) -> dict[str, float]:
    """For each person on the head of the network shelf: the share of their co-author weight that the viewer
    accounts for, as a rank among the head (1 = largest share). Empty without the co-author index."""
    if not coauthor_index.enabled():
        return {}
    mass = coauthor_index.hub_mass(db, head)
    share = {uid: aa.get(uid, 0.0) / mass[uid] for uid in head if mass.get(uid, 0.0) > 0.0}
    return _rank_scores(share) if share else {}


def rerank(db: Session, viewer_id: str, network_shelf: list[str], text_shelf: list[str], aa: dict[str, float],
           fingerprints: dict[str, Fingerprint]) -> tuple[list[str], list[str]]:
    text_head = {uid: fingerprints[uid] for uid in text_shelf[:HEAD] if uid in fingerprints}
    text_shelf = _reorder(text_shelf, text_view(db, viewer_id, text_head))
    network_shelf = _reorder(network_shelf, network_view(db, aa, network_shelf[:HEAD]))
    return network_shelf, text_shelf

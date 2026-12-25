"""Loop finding over plain dataclasses: pure and deterministic.

Cost is bounded so a few thousand listings run in seconds: pairs are scored with numpy, each need and each offer
keeps only its best `TOP_K` partners, and there is at most one edge per (giver, receiver). Ties are broken by a
stable hash of the two ids, so identical listings spread over many partners instead of all picking the same ones."""
from __future__ import annotations

import zlib
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

from agora.core.db import cosine

BAND_ORDER = {"S": 0, "M": 1, "L": 2}
MIN_SCORE = 0.2
TOP_K = 8
MAX_SIZE = 4  # people in one loop (2 and 3 are preferred; 4 only for people left over)
MAX_STEPS_PER_START = 2000  # bound on the search for a four-person loop from one person
_CHUNK = 256


@dataclass(frozen=True)
class Node:
    id: str
    user_id: str
    category: str = "skill"
    tags: frozenset[str] = frozenset()
    hours: float = 1.0
    band: str = "S"
    region: str = ""
    remote_ok: bool = True
    vec: tuple[float, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class Edge:
    giver: str
    receiver: str
    offer: str
    need: str
    score: float
    band_gap: int


@dataclass
class Loop:
    edges: list[Edge]
    score: float

    @property
    def users(self) -> list[str]:
        return [e.giver for e in self.edges]


def band_for(hours: float) -> str:
    return "S" if hours <= 2 else "M" if hours <= 8 else "L"


def _meets_in_person(a: Node, b: Node) -> bool:
    return bool(a.region) and a.region.casefold() == b.region.casefold()


def edge_score(offer: Node, need: Node) -> float | None:
    """None = a hard constraint fails. `build_edges` applies the same rules to whole arrays."""
    if offer.user_id == need.user_id:
        return None
    if offer.category != need.category and "other" not in (offer.category, need.category):
        return None
    if not (need.remote_ok and offer.remote_ok) and not _meets_in_person(offer, need):
        return None
    if offer.hours < need.hours:
        return None
    if BAND_ORDER[offer.band] - BAND_ORDER[need.band] > 1:
        return None
    sim = max(0.0, cosine(offer.vec, need.vec)) if offer.vec and need.vec else 0.0
    union = offer.tags | need.tags
    jac = len(offer.tags & need.tags) / len(union) if union else 0.0
    score = 0.7 * sim + 0.3 * jac
    return score if score >= MIN_SCORE else None


def _unit_rows(nodes: list[Node], dim: int) -> np.ndarray:
    out = np.zeros((len(nodes), dim), dtype=np.float32)
    for i, n in enumerate(nodes):
        if len(n.vec) == dim:
            out[i] = n.vec
    norms = np.linalg.norm(out, axis=1, keepdims=True)
    return out / np.where(norms == 0, 1.0, norms)


def _hashes(nodes: list[Node]) -> np.ndarray:
    return np.array([zlib.crc32(n.id.encode()) for n in nodes], dtype=np.uint64)


def _candidates(offers: list[Node], needs: list[Node], skip: frozenset[tuple[str, str]],
                top_k: int) -> dict[tuple[int, int], float]:
    """(offer index, need index) -> score, for the best `top_k` of every need and of every offer."""
    dim = max((len(n.vec) for n in [*offers, *needs]), default=0) or 1
    ovec, nvec = _unit_rows(offers, dim), _unit_rows(needs, dim)
    codes: dict[str, int] = {}

    def code(key: str) -> int:
        return codes.setdefault(key, len(codes))

    other = code("c:other")
    o_cat = np.array([code("c:" + o.category) for o in offers])
    o_user = np.array([code("u:" + o.user_id) for o in offers])
    o_region = np.array([code("r:" + o.region.casefold()) for o in offers])
    o_hours = np.array([o.hours for o in offers])
    o_band = np.array([BAND_ORDER[o.band] for o in offers])
    o_remote = np.array([o.remote_ok for o in offers])
    o_ntags = np.array([len(o.tags) for o in offers])
    by_tag: dict[str, list[int]] = {}
    for i, o in enumerate(offers):
        for t in o.tags:
            by_tag.setdefault(t, []).append(i)
    tag_index = {t: np.array(ix) for t, ix in by_tag.items()}
    offer_index = {o.id: i for i, o in enumerate(offers)}
    skipped: dict[str, list[int]] = {}
    for offer_id, need_id in skip:
        if offer_id in offer_index:
            skipped.setdefault(need_id, []).append(offer_index[offer_id])

    o_hash, n_hash = _hashes(offers), _hashes(needs)
    out: dict[tuple[int, int], float] = {}
    best_rank = np.full((len(offers), top_k), -1.0)  # per offer: its best needs so far
    best_need = np.full((len(offers), top_k), -1)
    best_score = np.zeros((len(offers), top_k))
    sims = np.empty((0, len(offers)), dtype=np.float32)
    for j, need in enumerate(needs):
        if j % _CHUNK == 0:  # one matrix product for many needs is far faster than one per need
            sims = np.clip(nvec[j:j + _CHUNK] @ ovec.T, 0, None)
        cat = code("c:" + need.category)
        mask = (o_user != code("u:" + need.user_id)) & (o_hours >= need.hours) & (o_band - BAND_ORDER[need.band] <= 1)
        if cat != other:
            mask &= (o_cat == cat) | (o_cat == other)
        here = (o_region == code("r:" + need.region.casefold())) if need.region else np.zeros(len(offers), dtype=bool)
        mask &= ((o_remote | here) if need.remote_ok else here)
        if need.id in skipped:
            mask[skipped[need.id]] = False
        idx = np.flatnonzero(mask)
        if not idx.size:
            continue
        inter = np.zeros(len(offers))
        for t in need.tags:
            if t in tag_index:
                inter[tag_index[t]] += 1
        union = np.maximum(o_ntags[idx] + len(need.tags) - inter[idx], 1)
        score = 0.7 * sims[j % _CHUNK][idx].astype(float) + 0.3 * inter[idx] / union
        keep = score >= MIN_SCORE
        idx, score = idx[keep], np.round(score[keep], 6)
        if not idx.size:
            continue
        mixed = ((o_hash[idx] ^ n_hash[j]) * np.uint64(2654435761)) & np.uint64(0xFFFFFFFF)
        rank = score + mixed.astype(float) / 2**32 * 1e-7
        top = np.argsort(-rank)[:top_k] if idx.size <= top_k else np.argpartition(-rank, top_k)[:top_k]
        for pos in top:
            out[(int(idx[pos]), j)] = float(score[pos])
        worst = np.argmin(best_rank[idx], axis=1)
        better = rank > best_rank[idx, worst]
        rows, cols = idx[better], worst[better]
        best_rank[rows, cols], best_need[rows, cols], best_score[rows, cols] = rank[better], j, score[better]
    for i, k in zip(*np.nonzero(best_need >= 0), strict=True):
        out[(int(i), int(best_need[i, k]))] = float(best_score[i, k])
    return out


def build_edges(offers: list[Node], needs: list[Node], blocked: Callable[[str, str], bool],
                skip: frozenset[tuple[str, str]] = frozenset(), top_k: int = TOP_K) -> list[Edge]:
    """At most one edge per (giver, receiver): their best offer/need pairing. `blocked(a, b)` removes a pair of
    people, `skip` removes single (offer id, need id) pairings."""
    offers = sorted(offers, key=lambda n: n.id)
    needs = sorted(needs, key=lambda n: n.id)
    if not offers or not needs:
        return []
    best: dict[tuple[str, str], Edge] = {}
    for (i, j), s in sorted(_candidates(offers, needs, skip, top_k).items()):
        o, n = offers[i], needs[j]
        e = Edge(o.user_id, n.user_id, o.id, n.id, s, BAND_ORDER[o.band] - BAND_ORDER[n.band])
        key = (e.giver, e.receiver)
        old = best.get(key)
        if old is None or (e.score, -e.band_gap) > (old.score, -old.band_gap):
            best[key] = e
    verdict: dict[frozenset[str], bool] = {}
    out: list[Edge] = []
    for (a, b), e in sorted(best.items()):
        pair = frozenset((a, b))
        if pair not in verdict:
            verdict[pair] = blocked(a, b)
        if not verdict[pair]:
            out.append(e)
    return out


def _loop_score(es: list[Edge]) -> float:
    avg = sum(e.score for e in es) / len(es)
    gaps = [e.band_gap for e in es]
    balance = 1.0 - (max(gaps) - min(gaps)) / 3.0 - 0.1 * sum(1 for g in gaps if g > 0)
    return avg * max(0.2, balance) + (0.15 if len(es) == 3 else 0.0)


def _loop(es: list[Edge]) -> Loop:
    return Loop(es, _loop_score(es))


def _order(lp: Loop) -> tuple:
    return (-lp.score, tuple((e.offer, e.need) for e in lp.edges))


def _adjacency(edges: list[Edge]) -> dict[str, dict[str, Edge]]:
    adj: dict[str, dict[str, Edge]] = {}
    for e in sorted(edges, key=lambda e: (e.giver, e.receiver, -e.score, e.offer, e.need)):
        adj.setdefault(e.giver, {}).setdefault(e.receiver, e)
    return adj


def candidate_loops(edges: list[Edge]) -> list[Loop]:
    """Every loop of two and three people, best first. Each is listed once, starting at its smallest user id."""
    adj = _adjacency(edges)
    out: list[Loop] = []
    for a, from_a in adj.items():
        for b, ab in from_a.items():
            if b <= a:
                continue
            for c, bc in adj.get(b, {}).items():
                if c == a:
                    out.append(_loop([ab, bc]))
                elif c > a and c != b and a in adj.get(c, {}):
                    out.append(_loop([ab, bc, adj[c][a]]))
    out.sort(key=_order)
    return out


def _four_from(a: str, adj: dict[str, dict[str, Edge]], used: set[str],
               blocked: Callable[[str, str], bool]) -> Loop | None:
    best: Loop | None = None
    steps = 0
    for b, ab in adj.get(a, {}).items():
        if b <= a or b in used:
            continue
        for c, bc in adj.get(b, {}).items():
            if c <= a or c == b or c in used or blocked(a, c):
                continue
            for d, cd in adj.get(c, {}).items():
                steps += 1
                if steps > MAX_STEPS_PER_START:
                    return best
                if d <= a or d in (b, c) or d in used or a not in adj.get(d, {}) or blocked(b, d):
                    continue
                lp = _loop([ab, bc, cd, adj[d][a]])
                if best is None or _order(lp) < _order(best):
                    best = lp
    return best


def select_loops(edges: list[Edge], blocked: Callable[[str, str], bool] | None = None,
                 max_size: int = MAX_SIZE) -> list[Loop]:
    """Greedy and deterministic: three-person loops first, then two, then four among whoever is left. Each person
    (so each offer and need) is used at most once. `blocked` is asked about the people in a four-person loop who
    do not help each other directly; direct pairs were already checked by `build_edges`."""
    cands = candidate_loops(edges)
    chosen: list[Loop] = []
    used: set[str] = set()
    for size in (3, 2):
        for lp in cands:
            if len(lp.edges) == size and not used.intersection(lp.users):
                used.update(lp.users)
                chosen.append(lp)
    if max_size >= 4:
        adj = _adjacency(edges)
        check = blocked or (lambda a, b: False)
        for a in sorted(adj):
            if a in used:
                continue
            lp = _four_from(a, adj, used, check)
            if lp:
                used.update(lp.users)
                chosen.append(lp)
    return chosen

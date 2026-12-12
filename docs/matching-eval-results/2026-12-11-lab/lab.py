"""Matching lab: offline comparison of author-author scorers on the held-out first-time co-author split.

Not production code. Reuses the harness split and metrics; every scorer ranks the SAME candidates per query
(everyone in the pool except the query and prior co-authors), full list, no retrieval cut.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter, defaultdict

import numpy as np
from scipy import sparse
from sklearn.feature_extraction.text import TfidfVectorizer

from agora.core.embeddings import HashingEmbedder, tokenize
from agora.modules.matching.evaluation.dataset import load_dataset, temporal_split
from agora.modules.matching.evaluation.metrics import (cluster_labels, ndcg_at, paired_bootstrap, recall_at,
                                                       reciprocal_rank, summarize)

MAX_WORKS = 30


def wtext(w: dict) -> str:
    return f"{w.get('title') or ''}. {w.get('abstract') or ''}"


def znorm_rows(S: np.ndarray) -> np.ndarray:
    """Per-query standardisation: each row minus its mean, over its std (diagonal ignored)."""
    M = S.astype(np.float64).copy()
    np.fill_diagonal(M, np.nan)
    mu = np.nanmean(M, axis=1, keepdims=True)
    sd = np.nanstd(M, axis=1, keepdims=True)
    sd[sd == 0] = 1.0
    Z = (S - mu) / sd
    return Z


def l2(X: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(X, axis=1, keepdims=True)
    n[n == 0] = 1.0
    return X / n


class Lab:
    def __init__(self, ds, cutoff: int, horizon: int = 2, max_works: int | None = MAX_WORKS):
        self.split = sp = temporal_split(ds, cutoff=cutoff, horizon=horizon)
        self.cutoff = cutoff
        self.ids = sp.candidates
        self.ix = {a: i for i, a in enumerate(self.ids)}
        self.works = {a: (sp.pre_works[a][:max_works] if max_works else sp.pre_works[a]) for a in self.ids}
        self.keys = {a.id: {k.lower() for k in a.keys} for a in ds.authors}
        self.queries = sp.queries
        self.pos = sp.positives
        n = len(self.ids)
        self.allowed = np.ones((n, n), dtype=bool)
        np.fill_diagonal(self.allowed, False)
        for a in self.ids:
            for p in sp.prior.get(a, ()):
                self.allowed[self.ix[a], self.ix[p]] = False
        # paper table
        self.paper_owner: list[int] = []
        self.paper_text: list[str] = []
        self.paper_year: list[int] = []
        self.paper_id: list[str] = []
        for a in self.ids:
            for w in self.works[a]:
                self.paper_owner.append(self.ix[a])
                self.paper_text.append(wtext(w))
                self.paper_year.append(int(w.get("year") or cutoff - 1))
                self.paper_id.append(str(w.get("id") or w.get("doi") or len(self.paper_id)))
        self.paper_owner_arr = np.array(self.paper_owner)
        self.clusters = cluster_labels(self.queries, [(q, p) for q in self.queries for p in self.pos[q]])

    # ---- scorers: each returns an (n, n) matrix, higher = better
    def hashing(self) -> np.ndarray:
        emb = HashingEmbedder(256)
        V = np.array(emb.embed([" ".join(wtext(w) for w in self.works[a]) for a in self.ids]))
        return V @ V.T

    def _tfidf_papers(self):
        if not hasattr(self, "_P"):
            vec = TfidfVectorizer(tokenizer=tokenize, lowercase=False, token_pattern=None, sublinear_tf=True,
                                  min_df=2, max_df=0.5, ngram_range=(1, 2), dtype=np.float32)
            self._P = vec.fit_transform(self.paper_text)  # rows L2-normalised
        return self._P

    def tfidf_concat(self) -> np.ndarray:
        vec = TfidfVectorizer(tokenizer=tokenize, lowercase=False, token_pattern=None, sublinear_tf=True,
                              min_df=2, max_df=0.5, ngram_range=(1, 2), dtype=np.float32)
        A = vec.fit_transform([" ".join(wtext(w) for w in self.works[a]) for a in self.ids])
        return (A @ A.T).toarray()

    def tfidf_centroid(self, tau: float | None = None) -> np.ndarray:
        """Mean of per-paper TF-IDF vectors (each paper counts once, long abstracts do not dominate)."""
        P = self._tfidf_papers()
        n = len(self.ids)
        w = np.ones(len(self.paper_owner)) if tau is None else np.exp(
            -(self.cutoff - 1 - np.array(self.paper_year)) / tau)
        M = sparse.csr_matrix((w, (self.paper_owner_arr, np.arange(len(w)))), shape=(n, len(w)))
        A = (M @ P).toarray()
        A = l2(A)
        return A @ A.T

    def paper_sims(self, P=None) -> np.ndarray:
        P = self._tfidf_papers() if P is None else P
        S = (P @ P.T)
        return S.toarray() if sparse.issparse(S) else S

    def late(self, PS: np.ndarray, topk: int = 1, agg: str = "mean") -> np.ndarray:
        """Multi-vector score: for each of a's papers, its best match among b's papers; averaged over a's papers;
        then made symmetric. PS is the paper-paper similarity matrix."""
        n = len(self.ids)
        owner = self.paper_owner_arr
        order = np.argsort(owner, kind="stable")
        assert (order == np.arange(len(owner))).all()
        starts = np.searchsorted(owner, np.arange(n))
        # best[p, b] = max over b's papers of PS[p, q]
        best = np.maximum.reduceat(PS, starts, axis=1)  # (papers, n)
        if agg == "mean":
            D = np.add.reduceat(best, starts, axis=0) / np.maximum(np.bincount(owner, minlength=n), 1)[:, None]
        else:  # top-k mean of each author's best paper matches
            D = np.zeros((n, n), dtype=np.float32)
            for i in range(n):
                rows = best[starts[i]:(starts[i + 1] if i + 1 < n else len(owner))]
                k = min(topk, len(rows))
                D[i] = np.sort(rows, axis=0)[-k:].mean(axis=0)
        return (D + D.T) / 2

    def topics(self) -> np.ndarray:
        docs = []
        for a in self.ids:
            c: Counter[str] = Counter()
            for w in self.works[a]:
                for t in w.get("topics") or []:
                    if isinstance(t, dict) and t.get("name"):
                        c[t["name"]] += 1
            docs.append(c)
        vocab = {t: i for i, t in enumerate(sorted({t for d in docs for t in d}))}
        X = np.zeros((len(docs), max(1, len(vocab))), dtype=np.float32)
        for i, d in enumerate(docs):
            for t, k in d.items():
                X[i, vocab[t]] = 1 + math.log(k)
        df = (X > 0).sum(axis=0)
        X *= np.log((1 + len(docs)) / (1 + df)) + 1
        X = l2(X)
        return X @ X.T

    def coauthor_sets(self) -> list[set[str]]:
        out = []
        for a in self.ids:
            mine = self.keys.get(a, set())
            s: set[str] = set()
            for w in self.split.pre_works[a]:  # full pre-cut-off history: the graph is cheap
                s |= {str(k).lower() for k in (w.get("coauthor_keys") or [])}
            out.append(s - mine)
        return out

    def graph(self, kind: str = "aa") -> np.ndarray:
        """Shared third co-authors. aa = Adamic/Adar (rare shared co-authors count more); cn = plain count."""
        sets = self.coauthor_sets()
        deg: Counter[str] = Counter(k for s in sets for k in s)
        n = len(sets)
        holders: dict[str, list[int]] = defaultdict(list)
        for i, s in enumerate(sets):
            for k in s:
                holders[k].append(i)
        G = np.zeros((n, n), dtype=np.float32)
        for k, hs in holders.items():
            if len(hs) < 2:
                continue
            wgt = 1.0 if kind == "cn" else 1.0 / math.log(1 + deg[k])
            idx = np.array(hs)
            G[np.ix_(idx, idx)] += wgt
        np.fill_diagonal(G, 0)
        return G

    # ---- evaluation
    def rank(self, S: np.ndarray) -> dict[str, list[str]]:
        out = {}
        for q in self.queries:
            i = self.ix[q]
            row = np.where(self.allowed[i], S[i], -np.inf)
            order = np.lexsort((np.arange(len(row)), -row))
            out[q] = [self.ids[j] for j in order if self.allowed[i, j]]
        return out

    def per_query(self, S: np.ndarray) -> dict[str, list[float]]:
        lists = self.rank(S)
        qs = self.queries
        return {"recall@10": [recall_at(lists[q], self.pos[q], 10) for q in qs],
                "recall@20": [recall_at(lists[q], self.pos[q], 20) for q in qs],
                "mrr": [reciprocal_rank(lists[q], self.pos[q]) for q in qs],
                "ndcg@10": [ndcg_at(lists[q], self.pos[q], 10) for q in qs]}


def fuse(mats: list[np.ndarray], weights: list[float] | None = None) -> np.ndarray:
    weights = weights or [1.0] * len(mats)
    return sum(w * znorm_rows(m) for w, m in zip(weights, mats, strict=True))


def rrf(mats: list[np.ndarray], k: int = 60) -> np.ndarray:
    out = np.zeros_like(mats[0], dtype=np.float64)
    for m in mats:
        ranks = (-m).argsort(axis=1).argsort(axis=1)
        out += 1.0 / (k + ranks + 1)
    return out


def report(name: str, labs: list[Lab], mats: dict[str, list[np.ndarray]], base: str, reps: int = 1000) -> dict:
    """Pool the queries of several labs (different cut-offs / slices); clusters stay separate per lab."""
    out = {}
    pq: dict[str, dict[str, list[float]]] = {}
    clusters: list[int] = []
    off = 0
    for lab in labs:
        clusters += [c + off for c in lab.clusters]
        off += (max(lab.clusters) + 1) if lab.clusters else 0
    for sysname, ms in mats.items():
        vals: dict[str, list[float]] = defaultdict(list)
        for lab, m in zip(labs, ms, strict=True):
            for k, v in lab.per_query(m).items():
                vals[k] += v
        pq[sysname] = vals
        out[sysname] = summarize(vals, reps, 7, clusters)
    print(f"\n## {name}: {sum(len(l.queries) for l in labs)} queries, {len(set(clusters))} clusters, "
          f"pool ~{int(np.mean([l.allowed[l.ix[q]].sum() for l in labs for q in l.queries]))}")
    print(f"{'system':<34}{'recall@10':>22}{'recall@20':>9}{'mrr':>8}{'ndcg@10':>9}   d recall@10 vs {base}")
    for sysname, s in out.items():
        r = s["recall@10"]
        d = paired_bootstrap(pq[sysname]["recall@10"], pq[base]["recall@10"], reps, 7, clusters=clusters) \
            if sysname != base else None
        dtxt = f"{d['mean']:+.3f} [{d['lo']:+.3f}, {d['hi']:+.3f}]" if d else ""
        print(f"{sysname:<34}{r['mean']:>7.3f} [{r['lo']:.3f}, {r['hi']:.3f}]{s['recall@20']['mean']:>9.3f}"
              f"{s['mrr']['mean']:>8.3f}{s['ndcg@10']['mean']:>9.3f}   {dtxt}")
        out[sysname]["delta_recall@10_vs_base"] = d
    return out


def standard_mats(lab: Lab) -> dict[str, np.ndarray]:
    n = len(lab.ids)
    rng = np.random.default_rng(7)
    PS = lab.paper_sims()
    m = {
        "random": rng.random((n, n)),
        "hashing-256 (today, sim only)": lab.hashing(),
        "tfidf one text per person": lab.tfidf_concat(),
        "tfidf mean of papers": lab.tfidf_centroid(),
        "tfidf mean of papers, recent x2": lab.tfidf_centroid(tau=4.0),
        "tfidf per-paper best match": lab.late(PS),
        "tfidf per-paper top3": lab.late(PS, topk=3, agg="topk"),
        "topics (OpenAlex labels)": lab.topics(),
        "shared co-authors (count)": lab.graph("cn"),
        "shared co-authors (Adamic-Adar)": lab.graph("aa"),
    }
    m["fused: text + topics"] = fuse([m["tfidf per-paper best match"], m["topics (OpenAlex labels)"]])
    m["fused: text + co-authors"] = fuse([m["tfidf per-paper best match"], m["shared co-authors (Adamic-Adar)"]])
    m["fused: text + topics + co-authors"] = fuse([m["tfidf per-paper best match"], m["topics (OpenAlex labels)"],
                                                   m["shared co-authors (Adamic-Adar)"]])
    m["rrf: text + topics + co-authors"] = rrf([m["tfidf per-paper best match"], m["topics (OpenAlex labels)"],
                                                m["shared co-authors (Adamic-Adar)"]])
    return m


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("datasets", nargs="+")
    p.add_argument("--cutoffs", default="2022")
    p.add_argument("--out")
    a = p.parse_args(argv)
    results = {}
    all_labs, all_mats = [], defaultdict(list)
    for path in a.datasets:
        ds = load_dataset(path)
        labs, mats = [], defaultdict(list)
        for c in [int(x) for x in a.cutoffs.split(",")]:
            lab = Lab(ds, c)
            if not lab.queries:
                continue
            labs.append(lab)
            for k, v in standard_mats(lab).items():
                mats[k].append(v)
                all_mats[k].append(v)
            all_labs.append(lab)
        results[path] = report(path, labs, mats, "hashing-256 (today, sim only)")
    if len(a.datasets) > 1:
        results["pooled"] = report("POOLED", all_labs, all_mats, "hashing-256 (today, sim only)")
    if a.out:
        with open(a.out, "w") as f:
            json.dump(results, f, indent=1, default=float)
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Lab 2: more cut-offs, production path with knob changes, neural per-paper vectors, learned fusion."""
from __future__ import annotations

import hashlib, json, math, os, sys
from collections import defaultdict
import numpy as np
from sklearn.linear_model import LogisticRegression

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lab import Lab, fuse, l2, report, rrf, wtext, znorm_rows  # noqa: E402
from agora.core.embeddings import HashingEmbedder  # noqa: E402
from agora.modules.matching import ranking, service  # noqa: E402
from agora.modules.matching.evaluation.dataset import load_dataset  # noqa: E402
from agora.modules.matching.evaluation.harness import run_production  # noqa: E402

BASE = "production today (word overlap)"


def prod_matrix(lab: Lab, weights: dict | None = None, pool_factor: int | None = None) -> np.ndarray:
    old_w, old_pf = dict(ranking.DEFAULT_WEIGHTS), service.POOL_FACTOR
    try:
        if weights:
            ranking.DEFAULT_WEIGHTS.update(weights)
        if pool_factor:
            service.POOL_FACTOR = pool_factor
        run = run_production(lab.split, HashingEmbedder(256), lab.queries)
    finally:
        ranking.DEFAULT_WEIGHTS.clear(); ranking.DEFAULT_WEIGHTS.update(old_w); service.POOL_FACTOR = old_pf
    n = len(lab.ids)
    S = np.full((n, n), -1e9)
    for q in lab.queries:
        top = run.top[q][10]
        top20 = [x for x in run.top[q][20] if x not in top]
        order = top + top20 + [x for x in run.full[q] if x not in set(top) | set(top20)]
        for r, x in enumerate(order):
            S[lab.ix[q], lab.ix[x]] = -r
    return S


class Neural:
    def __init__(self, path: str, dim: int = 256):
        z = np.load(path)
        self.map = {k: i for i, k in enumerate(z["keys"].tolist())}
        self.vecs = z["vecs"]
        self.dim = dim

    def papers(self, lab: Lab, center: bool) -> np.ndarray | None:
        idx = [self.map.get(hashlib.sha256(t.encode()).hexdigest()) for t in lab.paper_text]
        if any(i is None for i in idx):
            return None
        V = l2(self.vecs[idx][:, : self.dim].astype(np.float32))
        if center:
            V = l2(V - V.mean(axis=0, keepdims=True))
        return V


def neural_mats(lab: Lab, nn: Neural) -> dict[str, np.ndarray]:
    out = {}
    n = len(lab.ids)
    for center in (False, True):
        V = nn.papers(lab, center)
        if V is None:
            return {}
        tag = ", centred" if center else ""
        A = np.zeros((n, V.shape[1]), dtype=np.float32)
        np.add.at(A, lab.paper_owner_arr, V)
        A = l2(A)
        out[f"model: mean of paper vectors{tag}"] = A @ A.T
        if center:
            PS = V @ V.T
            out["model: per-paper best match, centred"] = lab.late(PS)
            out["_PSn"] = PS
    return out


def feature_mats(lab: Lab, nn: Neural | None) -> dict[str, np.ndarray]:
    PS = lab.paper_sims()
    f = {
        "text_person": lab.tfidf_concat(),
        "text_recent": lab.tfidf_centroid(tau=4.0),
        "text_paper": lab.late(PS),
        "topics": lab.topics(),
        "graph_aa": lab.graph("aa"),
    }
    sets = lab.coauthor_sets()
    n = len(sets)
    size = np.array([len(s) for s in sets], dtype=np.float32)
    cn = lab.graph("cn")
    union = size[:, None] + size[None, :] - cn
    f["graph_jacc"] = np.divide(cn, union, out=np.zeros_like(cn), where=union > 0)
    # second-order: friends of friends inside the pool (paths of length 2 through pool members who co-wrote with both)
    P = np.zeros((n, n), dtype=np.float32)
    for a in lab.ids:
        for p in lab.split.prior.get(a, ()):
            P[lab.ix[a], lab.ix[p]] = 1
    f["graph_pool2"] = P @ P
    if nn is not None:
        m = neural_mats(lab, nn)
        if m:
            f["model_mean"] = m["model: mean of paper vectors, centred"]
            f["model_paper"] = m["model: per-paper best match, centred"]
    return f


def stack(lab: Lab, feats: dict[str, np.ndarray], names: list[str]):
    """Per-query standardised features for every allowed (query, candidate) pair."""
    Z = {k: znorm_rows(feats[k]) for k in names}
    X, y, where = [], [], []
    for q in lab.queries:
        i = lab.ix[q]
        js = np.where(lab.allowed[i])[0]
        X.append(np.stack([Z[k][i, js] for k in names], axis=1))
        pos = {lab.ix[p] for p in lab.pos[q]}
        y.append(np.array([j in pos for j in js], dtype=int))
        where.append((i, js))
    return X, y, where


def learned(train: list[tuple[Lab, dict]], test: list[tuple[Lab, dict]], names: list[str]):
    Xs, ys = [], []
    for lab, feats in train:
        X, y, _ = stack(lab, feats, names)
        Xs += X; ys += y
    clf = LogisticRegression(C=0.1, class_weight="balanced", max_iter=500)
    clf.fit(np.concatenate(Xs), np.concatenate(ys))
    mats = []
    for lab, feats in test:
        n = len(lab.ids)
        S = np.zeros((n, n))
        X, _, where = stack(lab, feats, names)
        for x, (i, js) in zip(X, where, strict=True):
            S[i, js] = clf.decision_function(x)
        mats.append(S)
    return mats, dict(zip(names, np.round(clf.coef_[0], 3).tolist(), strict=True))


def main() -> None:
    cutoffs = [int(c) for c in sys.argv[1].split(",")]
    paths = sys.argv[2:]
    nn = None
    import os
    try:
        nn = None if os.environ.get("NO_NN") else Neural(os.environ.get("LAB_PAPER_VECTORS", "papers.npz"))
    except Exception as e:  # noqa: BLE001
        print("no neural vectors:", e)
    by_slice: dict[str, list[tuple[Lab, dict]]] = {}
    mats: dict[str, dict[str, list[np.ndarray]]] = {}
    for p in paths:
        ds = load_dataset(p)
        name = p.split("/")[-1].replace("-300.json", "")
        by_slice[name], mats[name] = [], defaultdict(list)
        for c in cutoffs:
            lab = Lab(ds, c)
            if len(lab.queries) < 10:
                continue
            f = feature_mats(lab, nn)
            by_slice[name].append((lab, f))
            m = mats[name]
            m[BASE].append(prod_matrix(lab))
            m["production, no cross-field bonus"].append(prod_matrix(lab, {"cross": 0.0}))
            m["production, co-author weight x5"].append(prod_matrix(lab, {"coauthors": 1.0}))
            m["production, x5 and look at everyone"].append(prod_matrix(lab, {"coauthors": 1.0}, pool_factor=60))
            m["words, one text per person (tf-idf)"].append(f["text_person"])
            m["words, best-matching papers"].append(f["text_paper"])
            if "model_mean" in f:
                nm = neural_mats(lab, nn)
                for k in ("model: mean of paper vectors", "model: mean of paper vectors, centred",
                          "model: per-paper best match, centred"):
                    m[k].append(nm[k])
                m["hybrid: words + model"].append(fuse([f["text_person"], f["model_mean"]]))
            m["topics (OpenAlex labels)"].append(f["topics"])
            m["shared co-authors (Adamic-Adar)"].append(f["graph_aa"])
            m["network first, words break ties"].append(
                znorm_rows(f["graph_aa"]) + 0.25 * znorm_rows(f["text_person"]))
            print(name, c, "queries", len(lab.queries), flush=True)
    names = [k for k in next(iter(by_slice.values()))[0][1]]
    slices = list(by_slice)
    weights = {}
    for test in slices:
        train = [x for s in slices if s != test for x in by_slice[s]]
        for label, cols in (("learned mix, all signals (trained on the other field)", names),
                            ("learned mix, no network (trained on the other field)",
                             [k for k in names if not k.startswith("graph")])):
            ms, w = learned(train, by_slice[test], cols)
            mats[test][label] = ms
            weights[f"{label} -> {test}"] = w
    results = {}
    for s in slices:
        results[s] = report(s, [l for l, _ in by_slice[s]], mats[s], BASE)
    all_labs = [l for s in slices for l, _ in by_slice[s]]
    pooled = {k: [m for s in slices for m in mats[s][k]] for k in mats[slices[0]]}
    results["pooled"] = report("POOLED", all_labs, pooled, BASE)
    results["weights"] = weights
    print(json.dumps(weights, indent=1))
    json.dump(results, open(f"r-{'-'.join(map(str, cutoffs))}{'-nonn' if nn is None else ''}.json", "w"), indent=1, default=float)


if __name__ == "__main__":
    main()

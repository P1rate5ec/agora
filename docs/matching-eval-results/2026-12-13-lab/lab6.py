"""Lab 6: do both-direction scoring and exposure caps help? Numpy model of the network ranker (two shelves,
per-viewer standardised signals, 60/40 interleave, earlier co-authors set aside), every member is a viewer.
Not the production code path: it shows direction and size before anything is built."""
import json, sys
from collections import defaultdict
import numpy as np
sys.path.insert(0, "/home/user/matchlab")
from lab import Lab
from agora.modules.matching.evaluation.dataset import load_dataset
from agora.modules.matching.evaluation.metrics import paired_bootstrap, recall_at, summarize
from agora.modules.matching.network import interleave

def zrows(S, allowed):
    M = np.where(allowed, S, np.nan)
    mu = np.nanmean(M, axis=1, keepdims=True); sd = np.nanstd(M, axis=1, keepdims=True); sd[sd == 0] = 1
    return (S - mu) / sd

def pct(score, mask):
    """Row-wise percentile (1 = best) of each allowed entry among the row's masked entries; 0 outside the mask."""
    P = np.zeros_like(score, dtype=float)
    for i in range(score.shape[0]):
        idx = np.flatnonzero(mask[i])
        if len(idx):
            order = idx[np.lexsort((idx, -score[i, idx]))]
            P[i, order] = 1.0 - np.arange(len(order)) / len(order)
    return P

def lists(lab, F, Zs, G, mutual=None, cap=None, order=None, depth=20):
    """Top lists for every member. mutual: None | 'harmonic' | 'mild'. cap: max times a person is shown in top 10."""
    n = len(lab.ids); A = lab.allowed
    net_mask = A & (G > 0)
    Pn, Pt = pct(F, net_mask), pct(Zs, A)
    if mutual == "harmonic":
        Sn = np.where((Pn > 0) & (Pn.T > 0), 2 * Pn * Pn.T / (Pn + Pn.T + 1e-12), 0); St = 2 * Pt * Pt.T / (Pt + Pt.T + 1e-12)
    elif mutual == "mild":
        Sn, St = Pn + 0.5 * Pn.T, Pt + 0.5 * Pt.T
    else:
        Sn, St = Pn, Pt
    shown = np.zeros(n, dtype=int); out = {}
    for i in (order if order is not None else range(n)):
        ni = np.flatnonzero(net_mask[i]); ti = np.flatnonzero(A[i])
        ns = [int(j) for j in ni[np.lexsort((ni, -Sn[i, ni]))]]; ts = [int(j) for j in ti[np.lexsort((ti, -St[i, ti]))]]
        ok = (lambda j: shown[j] < cap) if cap else None
        picks = [j for j, _ in interleave(ns, ts, depth, allowed=ok)]
        if cap and len(picks) < depth:  # capped people only fill places nobody else can
            picks += [j for j, _ in interleave(ns, ts, depth * 3) if j not in picks][:depth - len(picks)]
        for j in picks[:10]: shown[j] += 1
        out[i] = picks
    return out, shown

def gini(x):
    x = np.sort(np.asarray(x, dtype=float)); n = len(x)
    return float((2 * np.arange(1, n + 1) - n - 1) @ x / (n * x.sum())) if x.sum() else 0.0

VARIANTS = {"network ranker (as built)": {}, "both directions, harmonic mean": {"mutual": "harmonic"},
            "both directions, mild (own view + half of theirs)": {"mutual": "mild"},
            "exposure cap 30 (3x average)": {"cap": 30}, "exposure cap 20 (2x average)": {"cap": 20},
            "exposure cap 15": {"cap": 15},
            "mild both directions + cap 20": {"mutual": "mild", "cap": 20}}
cutoffs = [int(c) for c in sys.argv[1].split(",")]
pq = {v: defaultdict(list) for v in VARIANTS}; expo = {v: [] for v in VARIANTS}; clusters = []; off = 0
for p in sys.argv[2:]:
    ds = load_dataset(p)
    for c in cutoffs:
        lab = Lab(ds, c)
        S, G = lab.hashing(), lab.graph("aa")
        Zs, Zn = zrows(S, lab.allowed), zrows(G, lab.allowed)
        F = Zn + 0.25 * Zs
        order = np.random.default_rng(7).permutation(len(lab.ids))
        clusters += [l + off for l in lab.clusters]; off += max(lab.clusters) + 1
        for v, kw in VARIANTS.items():
            L, shown = lists(lab, F, Zs, G, order=order if kw.get("cap") else None, **kw)
            for q in lab.queries:
                top = [lab.ids[j] for j in L[lab.ix[q]]]
                pq[v]["recall@10"].append(recall_at(top, lab.pos[q], 10)); pq[v]["recall@20"].append(recall_at(top, lab.pos[q], 20))
            expo[v].append({"max": int(shown.max()), "gini": gini(shown), "never": float((shown == 0).mean()),
                            "top5pct_share": float(np.sort(shown)[-max(1, len(shown) // 20):].sum() / shown.sum())})
        print(p.split("/")[-1], c, flush=True)
out = {"n_queries": len(clusters), "n_clusters": len(set(clusters))}
base = "network ranker (as built)"
for v in VARIANTS:
    sm = summarize(pq[v], 1000, 7, clusters)
    d = paired_bootstrap(pq[v]["recall@10"], pq[base]["recall@10"], 1000, 7, clusters=clusters) if v != base else None
    e = {k: float(np.mean([x[k] for x in expo[v]])) for k in expo[v][0]}
    out[v] = {"recall@10": sm["recall@10"], "recall@20": sm["recall@20"], "delta_vs_as_built": d, "exposure": e}
    print(f"{v:<52} r@10 {sm['recall@10']['mean']:.3f} [{sm['recall@10']['lo']:.3f},{sm['recall@10']['hi']:.3f}]",
          (f"d {d['mean']:+.3f} [{d['lo']:+.3f},{d['hi']:+.3f}]" if d else " " * 8),
          f"max {e['max']:.0f} gini {e['gini']:.2f} never {e['never']:.1%} top5% {e['top5pct_share']:.1%}", flush=True)
json.dump(out, open("/home/user/matchlab/r-mutual-exposure.json", "w"), indent=1, default=float)

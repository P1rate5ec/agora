"""Lab 6b: cheap forms of the both-direction score that production could afford. Only the first M people of each
shelf are re-ordered; the other person's view is exact, or cut to their K nearest (text), or a hub proxy (network)."""
import json, sys
from collections import defaultdict
import numpy as np
sys.path.insert(0, "/home/user/matchlab")
from lab import Lab
from lab6 import zrows, pct, gini
from agora.modules.matching.evaluation.dataset import load_dataset
from agora.modules.matching.evaluation.metrics import paired_bootstrap, recall_at, summarize
from agora.modules.matching.network import interleave

def lists(lab, F, Zs, G, S, M=None, text_rev=None, net_rev=None, K=50, w=0.5, depth=20):
    n = len(lab.ids); A = lab.allowed; net_mask = A & (G > 0)
    Pn, Pt = pct(F, net_mask), pct(Zs, A)
    if text_rev == "exact": Rt = Pt.T
    elif text_rev == "topk":  # the other person's K nearest (nobody set aside: they are not the viewer)
        R = np.zeros((n, n)); B = ~np.eye(n, dtype=bool)
        for j in range(n):
            idx = np.flatnonzero(B[j]); o = idx[np.lexsort((idx, -S[j, idx]))][:K]
            R[j, o] = 1.0 - np.arange(len(o)) / K
        Rt = R.T
    else: Rt = None
    if net_rev == "exact": Rn = Pn.T
    elif net_rev == "mass":  # share of the other person's whole co-author weight that the viewer accounts for
        mass = G.sum(axis=1, keepdims=True); mass[mass == 0] = 1; Rn = pct((G / mass).T, net_mask)
    else: Rn = None
    shown = np.zeros(n, dtype=int); out = {}
    for i in range(n):
        ni = np.flatnonzero(net_mask[i]); ti = np.flatnonzero(A[i])
        ns = [int(j) for j in ni[np.lexsort((ni, -Pn[i, ni]))]]; ts = [int(j) for j in ti[np.lexsort((ti, -Pt[i, ti]))]]
        def rerank(lst, P, R):
            if R is None or M is None: return lst
            head = lst[:M]; pos = {j: 1.0 - r / max(len(head), 1) for r, j in enumerate(head)}
            head = sorted(head, key=lambda j: (-(pos[j] + w * R[i, j]), j))
            return head + lst[M:]
        ns, ts = rerank(ns, Pn, Rn), rerank(ts, Pt, Rt)
        picks = [j for j, _ in interleave(ns, ts, depth)]
        for j in picks[:10]: shown[j] += 1
        out[i] = picks
    return out, shown

VARIANTS = {"network ranker (as built)": {},
            "top 30 re-ordered, exact other view, w 0.5": dict(M=30, text_rev="exact", net_rev="exact"),
            "top 30, exact, w 1.0": dict(M=30, text_rev="exact", net_rev="exact", w=1.0),
            "top 20, exact, w 0.5": dict(M=20, text_rev="exact", net_rev="exact"),
            "top 30, text: their 50 nearest; network: exact": dict(M=30, text_rev="topk", net_rev="exact"),
            "top 30, text: their 50 nearest; network: hub proxy": dict(M=30, text_rev="topk", net_rev="mass"),
            "top 30, text: their 50 nearest; network untouched": dict(M=30, text_rev="topk"),
            "top 30, text: their 100 nearest; network: hub proxy": dict(M=30, text_rev="topk", net_rev="mass", K=100),
            "top 30, hub proxy only (text untouched)": dict(M=30, net_rev="mass"),
            "top 30, their 50 nearest + hub proxy, w 1.0": dict(M=30, text_rev="topk", net_rev="mass", w=1.0)}
cutoffs = [int(c) for c in sys.argv[1].split(",")]
pq = {v: defaultdict(list) for v in VARIANTS}; expo = {v: [] for v in VARIANTS}; clusters = []; off = 0
for p in sys.argv[2:]:
    ds = load_dataset(p)
    for c in cutoffs:
        lab = Lab(ds, c); S, G = lab.hashing(), lab.graph("aa")
        Zs, Zn = zrows(S, lab.allowed), zrows(G, lab.allowed); F = Zn + 0.25 * Zs
        clusters += [l + off for l in lab.clusters]; off += max(lab.clusters) + 1
        for v, kw in VARIANTS.items():
            L, shown = lists(lab, F, Zs, G, S, **kw)
            for q in lab.queries:
                top = [lab.ids[j] for j in L[lab.ix[q]]]
                pq[v]["recall@10"].append(recall_at(top, lab.pos[q], 10)); pq[v]["recall@20"].append(recall_at(top, lab.pos[q], 20))
            expo[v].append({"max": int(shown.max()), "gini": gini(shown), "never": float((shown == 0).mean())})
out = {"n_queries": len(clusters), "n_clusters": len(set(clusters))}; base = "network ranker (as built)"
for v in VARIANTS:
    sm = summarize(pq[v], 1000, 7, clusters)
    d = paired_bootstrap(pq[v]["recall@10"], pq[base]["recall@10"], 1000, 7, clusters=clusters) if v != base else None
    e = {k: float(np.mean([x[k] for x in expo[v]])) for k in expo[v][0]}
    out[v] = {"recall@10": sm["recall@10"], "recall@20": sm["recall@20"], "delta_vs_as_built": d, "exposure": e}
    print(f"{v:<52} r@10 {sm['recall@10']['mean']:.3f}", (f"d {d['mean']:+.3f} [{d['lo']:+.3f},{d['hi']:+.3f}]" if d else " " * 8),
          f"r@20 {sm['recall@20']['mean']:.3f} max {e['max']:.0f} gini {e['gini']:.2f} never {e['never']:.1%}", flush=True)
json.dump(out, open("/home/user/matchlab/r-mutual-cheap.json", "w"), indent=1, default=float)

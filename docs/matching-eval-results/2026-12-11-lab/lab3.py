"""Lab 3: who are the positives (network-near vs far, same vs other field), and what do shelf-mixed lists find?"""
import json, os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lab import Lab, znorm_rows
from agora.modules.matching.evaluation.dataset import load_dataset
from agora.modules.matching.evaluation.metrics import summarize, paired_bootstrap

cutoffs = [2020, 2022, 2024]
rows = []
acc = {k: [] for k in ("words", "network", "mix 5 network + 5 words", "mix 3 network + 7 words", "network then words",
                         "words|far", "network|far", "mix5|far", "words|near", "network|near", "mix5|near",
                         "words|xfield", "network|xfield", "mix5|xfield")}
clusters, off = [], 0
stats = {"pos": 0, "pos_near": 0, "pos_xfield": 0, "q": 0, "prior_in_top10_words": [], "prior_in_top10_net": [],
         "q_with_any_network_cand": 0, "net_cands": []}
for path in sys.argv[1:]:
    ds = load_dataset(path)
    for c in cutoffs:
        lab = Lab(ds, c)
        W, G = lab.tfidf_concat(), lab.graph("aa")
        clusters += [x + off for x in lab.clusters]; off += max(lab.clusters) + 1
        n = len(lab.ids)
        for q in lab.queries:
            i = lab.ix[q]
            ok = lab.allowed[i]
            cand = np.where(ok)[0]
            w_order = cand[np.argsort(-W[i, cand], kind="stable")]
            net = cand[G[i, cand] > 0]
            g_order = net[np.argsort(-G[i, net], kind="stable")]
            def mix(k):
                out = list(g_order[:k])
                for j in w_order:
                    if len(out) >= 10: break
                    if j not in out: out.append(j)
                return out
            lists = {"words": list(w_order[:10]), "network": list(g_order[:10]), "mix 5 network + 5 words": mix(5),
                     "mix 3 network + 7 words": mix(3), "network then words": mix(10)}
            pos = {lab.ix[p] for p in lab.pos[q]}
            near = {p for p in pos if G[i, p] > 0}
            xf = {p for p in pos if lab.split.top_field[lab.ids[p]] != lab.split.top_field[q]}
            stats["pos"] += len(pos); stats["pos_near"] += len(near); stats["pos_xfield"] += len(xf); stats["q"] += 1
            stats["q_with_any_network_cand"] += int(len(net) > 0); stats["net_cands"].append(len(net))
            for name, l in lists.items():
                acc[name].append(len(pos & set(l)) / len(pos))
            for tag, sub in (("far", pos - near), ("near", near), ("xfield", xf)):
                for name, key in (("words", "words"), ("network", "network"), ("mix5", "mix 5 network + 5 words")):
                    acc[f"{name}|{tag}"].append(len(sub & set(lists[key])) / len(sub) if sub else np.nan)
            # cold network: how many of the top 10 are people the member already publishes with
            allc = np.array([j for j in range(n) if j != i])
            pri = {lab.ix[p] for p in lab.split.prior.get(q, ())}
            stats["prior_in_top10_words"].append(len(pri & set(allc[np.argsort(-W[i, allc], kind='stable')][:10])))
            stats["prior_in_top10_net"].append(len(pri & set(allc[np.argsort(-G[i, allc], kind='stable')][:10])))
print(f"queries {stats['q']}  positives {stats['pos']}  share with a shared co-author {stats['pos_near']/stats['pos']:.2f}  "
      f"share other primary field {stats['pos_xfield']/stats['pos']:.2f}")
print(f"queries with at least one network candidate {stats['q_with_any_network_cand']/stats['q']:.2f}; "
      f"network candidates per query median {np.median(stats['net_cands'])}, pool ~270")
print(f"cold network: of the top 10, already co-authors: words {np.mean(stats['prior_in_top10_words']):.2f}, "
      f"network {np.mean(stats['prior_in_top10_net']):.2f}")
for k, v in acc.items():
    a = np.array(v, dtype=float); m = ~np.isnan(a)
    cl = [c for c, keep in zip(clusters, m) if keep]
    s = summarize({"r": a[m].tolist()}, 1000, 7, cl)["r"]
    print(f"{k:<28} recall@10 {s['mean']:.3f} [{s['lo']:.3f}, {s['hi']:.3f}]  n={int(m.sum())}")
d = paired_bootstrap(acc["mix 5 network + 5 words"], acc["network"], 1000, 7, clusters=clusters)
print("mix5 - network", d)
d = paired_bootstrap(acc["mix 5 network + 5 words"], acc["words"], 1000, 7, clusters=clusters)
print("mix5 - words", d)

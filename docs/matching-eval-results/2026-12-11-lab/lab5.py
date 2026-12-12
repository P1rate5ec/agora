"""Lab 5: cold network (nobody connected yet, as on a new server). Do existing co-authors crowd out new ones,
and does setting them aside (network ranker, known author identity) fix it? Real production path."""
import json, os, sys
from collections import defaultdict
sys.path.insert(0, "/home/user/matchlab")
from agora.core.embeddings import HashingEmbedder
from agora.modules.matching import deps
from agora.modules.matching.evaluation.dataset import load_dataset, temporal_split
from agora.modules.matching.evaluation.evaluate import production_per_query, summarize
from agora.modules.matching.evaluation.harness import run_production
from agora.modules.matching.evaluation.metrics import cluster_labels, paired_bootstrap

def run(split, mode, identity, keys):
    old = deps.own_author_keys
    deps.own_author_keys = (lambda db, uid: set(keys.get(uid, ()))) if identity else (lambda db, uid: None)
    if mode == "network": os.environ["AGORA_MATCHING_RANKER"] = "network"
    try:
        return run_production(split, HashingEmbedder(256), split.queries, prior_connected=False)
    finally:
        os.environ.pop("AGORA_MATCHING_RANKER", None); deps.own_author_keys = old

SYS = {"classic": ("classic", True), "network ranker, identity unknown": ("network", False),
       "network ranker, colleagues set aside": ("network", True)}
cutoffs = [int(c) for c in sys.argv[1].split(",")]
pq = {s: defaultdict(list) for s in SYS}; prior_in_top = {s: [] for s in SYS}; clusters = []; off = 0
for p in sys.argv[2:]:
    ds = load_dataset(p); keys = {a.id: set(a.keys) for a in ds.authors}
    for c in cutoffs:
        sp = temporal_split(ds, cutoff=c, horizon=2)
        lab = cluster_labels(sp.queries, [(q, x) for q in sp.queries for x in sp.positives[q]])
        clusters += [l + off for l in lab]; off += max(lab) + 1
        for s, (mode, ident) in SYS.items():
            r = run(sp, mode, ident, keys)
            for k, v in production_per_query(r, sp.positives, sp.queries).items(): pq[s][k] += v
            prior_in_top[s] += [len(set(r.top[q][10]) & sp.prior.get(q, set())) for q in sp.queries]
        print(p.split("/")[-1], c, flush=True)
out = {"n_queries": len(clusters), "n_clusters": len(set(clusters))}
for s in SYS:
    sm = summarize(pq[s], 1000, 7, clusters)
    d = paired_bootstrap(pq[s]["recall@10"], pq["classic"]["recall@10"], 1000, 7, clusters=clusters) if s != "classic" else None
    out[s] = {"recall@10": sm["recall@10"], "recall@20": sm["recall@20"], "delta_vs_classic": d,
              "existing_coauthors_in_top10_mean": sum(prior_in_top[s]) / len(prior_in_top[s])}
    print(s, sm["recall@10"], d, out[s]["existing_coauthors_in_top10_mean"], flush=True)
json.dump(out, open("/home/user/matchlab/r-cold-network.json", "w"), indent=1, default=float)

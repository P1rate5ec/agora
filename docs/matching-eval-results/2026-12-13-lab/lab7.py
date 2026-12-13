"""Lab 7: the new switches through the real production path, new-server case (nobody connected, everyone has a
known author identity): co-author index (must change nothing) and both-direction scoring."""
import json, os, sys
from collections import defaultdict
sys.path.insert(0, "/home/user/matchlab")
from agora.core.embeddings import HashingEmbedder
from agora.modules.matching import deps
from agora.modules.matching.evaluation.dataset import load_dataset, temporal_split
from agora.modules.matching.evaluation.evaluate import production_per_query, summarize
from agora.modules.matching.evaluation.harness import run_production
from agora.modules.matching.evaluation.metrics import cluster_labels, paired_bootstrap

import contextlib
from agora.modules.matching.evaluation import harness
_world = harness.evaluation_world
@contextlib.contextmanager
def world(split, connected):
    # main's ranker counts a co-author link only for people the viewer may see something of; the harness shows
    # nothing of anybody, so give every candidate one visible, neutral field.
    with _world(split, connected):
        deps.visible_profile = lambda db, uid, viewer: {"career_stage": "postdoc"}
        yield
harness.evaluation_world = world

def run(split, env, keys):
    old = deps.own_author_keys
    deps.own_author_keys = lambda db, uid: set(keys.get(uid, ()))
    os.environ.update(env)
    try:
        return run_production(split, HashingEmbedder(256), split.queries, prior_connected=False)
    finally:
        for k in env: os.environ.pop(k, None)
        deps.own_author_keys = old

N = {"AGORA_MATCHING_RANKER": "network"}; IX = {"AGORA_MATCHING_COAUTHOR_INDEX": "on"}; MU = {"AGORA_MATCHING_MUTUAL": "on"}
SYS = {"network ranker (as merged)": N, "+ co-author index": N | IX, "+ both directions, text only (no index)": N | MU,
       "+ both directions with index": N | IX | MU}
BASE = "network ranker (as merged)"
cutoffs = [int(c) for c in sys.argv[1].split(",")]
pq = {s: defaultdict(list) for s in SYS}; prior_in_top = {s: [] for s in SYS}; clusters = []; off = 0; tops = {s: [] for s in SYS}
for p in sys.argv[2:]:
    ds = load_dataset(p); keys = {a.id: set(a.keys) for a in ds.authors}
    for c in cutoffs:
        sp = temporal_split(ds, cutoff=c, horizon=2)
        lab = cluster_labels(sp.queries, [(q, x) for q in sp.queries for x in sp.positives[q]])
        clusters += [l + off for l in lab]; off += max(lab) + 1
        for s, env in SYS.items():
            r = run(sp, env, keys)
            for k, v in production_per_query(r, sp.positives, sp.queries).items(): pq[s][k] += v
            prior_in_top[s] += [len(set(r.top[q][10]) & sp.prior.get(q, set())) for q in sp.queries]
            tops[s] += [tuple(r.top[q][10]) for q in sp.queries]
        print(p.split("/")[-1], c, flush=True)
out = {"n_queries": len(clusters), "n_clusters": len(set(clusters))}
for s in SYS:
    sm = summarize(pq[s], 1000, 7, clusters)
    d = paired_bootstrap(pq[s]["recall@10"], pq[BASE]["recall@10"], 1000, 7, clusters=clusters) if s != BASE else None
    out[s] = {"recall@10": sm["recall@10"], "recall@20": sm["recall@20"], "delta_vs_as_merged": d,
              "existing_coauthors_in_top10_mean": sum(prior_in_top[s]) / len(prior_in_top[s])}
    print(s, sm["recall@10"], d, out[s]["existing_coauthors_in_top10_mean"], flush=True)
json.dump(out, open("/home/user/matchlab/r-switches-real-path.json", "w"), indent=1, default=float)

print("index lists identical to scan:", tops["+ co-author index"] == tops[BASE])
print("lists changed by both directions:", sum(a != b for a, b in zip(tops["+ both directions with index"], tops[BASE])), "of", len(tops[BASE]))

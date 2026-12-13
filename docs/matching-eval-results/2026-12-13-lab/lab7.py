"""Lab 7: the new switches through the real production path, new-server case (nobody connected, everyone has a
known author identity): co-author index (must change nothing) and both-direction scoring.
One slice per process (slow: about 20 minutes each): `lab7.py run <cutoff> <dataset.json> <out.json>` for each
slice, then `lab7.py merge <out.json>...` in the same order every time."""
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

if sys.argv[1] == "run":
    c, p, dest = int(sys.argv[2]), sys.argv[3], sys.argv[4]
    ds = load_dataset(p); keys = {a.id: set(a.keys) for a in ds.authors}
    sp = temporal_split(ds, cutoff=c, horizon=2)
    out = {"clusters": cluster_labels(sp.queries, [(q, x) for q in sp.queries for x in sp.positives[q]]), "systems": {}}
    for s, env in SYS.items():
        r = run(sp, env, keys)
        out["systems"][s] = {"pq": production_per_query(r, sp.positives, sp.queries),
                             "prior": [len(set(r.top[q][10]) & sp.prior.get(q, set())) for q in sp.queries],
                             "tops": [list(r.top[q][10]) for q in sp.queries]}
        print(p.split("/")[-1], c, s, flush=True)
    json.dump(out, open(dest, "w"), default=float)
else:
    pq = {s: defaultdict(list) for s in SYS}; prior = {s: [] for s in SYS}; tops = {s: [] for s in SYS}; clusters = []; off = 0
    for path in sys.argv[2:]:
        d = json.load(open(path))
        clusters += [l + off for l in d["clusters"]]; off += max(d["clusters"]) + 1
        for s in SYS:
            for k, v in d["systems"][s]["pq"].items(): pq[s][k] += v
            prior[s] += d["systems"][s]["prior"]; tops[s] += [tuple(t) for t in d["systems"][s]["tops"]]
    out = {"n_queries": len(clusters), "n_clusters": len(set(clusters))}
    for s in SYS:
        sm = summarize(pq[s], 1000, 7, clusters)
        d = paired_bootstrap(pq[s]["recall@10"], pq[BASE]["recall@10"], 1000, 7, clusters=clusters) if s != BASE else None
        out[s] = {"recall@10": sm["recall@10"], "recall@20": sm["recall@20"], "delta_vs_as_merged": d,
                  "existing_coauthors_in_top10_mean": sum(prior[s]) / len(prior[s]),
                  "lists_changed_vs_as_merged": sum(a != b for a, b in zip(tops[s], tops[BASE]))}
        print(s, sm["recall@10"], sm["recall@20"], d, out[s]["lists_changed_vs_as_merged"], flush=True)
    json.dump(out, open("r-switches-real-path.json", "w"), indent=1, default=float)

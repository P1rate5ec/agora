"""Lab 9 (2026-12-23): (1) proof that lists and cards are identical before and after a code change with the switches
off, (2) the switches of 2026-12-23 where publication records can measure them.

`lab9.py run <cutoff> <dataset.json> <out.json> <system>...` runs the real production path (`run_production` of the
evaluation harness) for the named systems and keeps every card. PYTHONPATH decides which checkout is measured.
`lab9.py same <a.json> <b.json>` compares two runs card by card.
`lab9.py merge <out.json>...` scores recall@10/@20 with paired cluster-bootstrap differences (one argument per slice).

`*-connected`: earlier co-authors are connections (never suggested), the standard test. `*-new`: a new server, nobody
connected. In the network and `classic-visible` systems every candidate shows one neutral profile field, as in lab7:
the harness shows nothing of anybody, and no ranker then uses co-authors. `BOTH_LIMITS` systems are asked for 10 and 20
people, the others for 10 only (time)."""
import contextlib
import hashlib
import json
import logging
import os
import sys
from collections import defaultdict

from agora.core.embeddings import HashingEmbedder
from agora.modules.matching import deps, service
from agora.modules.matching.evaluation import harness
from agora.modules.matching.evaluation.dataset import load_dataset, temporal_split
from agora.modules.matching.evaluation.metrics import cluster_labels, paired_bootstrap

logging.getLogger("agora.matching").setLevel(logging.CRITICAL)  # the harness has no integrations tables: one trace per member
NET = {"AGORA_MATCHING_RANKER": "network"}
FULL = NET | {"AGORA_MATCHING_COAUTHOR_INDEX": "on", "AGORA_MATCHING_MUTUAL": "on"}
Q = {"AGORA_MATCHING_QUESTIONS": "on"}
OPT = {"AGORA_MATCHING_RECOGNITION": "on"}
# name -> (environment, earlier co-authors connected?, distance dial 1..5 for everybody or None, share opted out)
SYS = {
    "classic-connected": ({}, True, None, 0.0),
    "classic-new": ({}, False, None, 0.0),
    "network-connected": (NET, True, None, 0.0),
    "network-new": (NET, False, None, 0.0),
    "network+index+mutual-new": (FULL, False, None, 0.0),
    "classic-visible-connected": ({}, True, None, 0.0),
    "classic-visible-new": ({}, False, None, 0.0),
    "classic-visible-new-switches-on": (Q | OPT, False, None, 0.0),
    "network-new-switches-on": (NET | Q | OPT, False, None, 0.0),
    **{f"{base}-new-dial{d}": (env | Q, False, d, 0.0) for d in (1, 2, 3, 4, 5)
       for base, env in (("classic-visible", {}), ("network", NET))},
    **{f"network-new-optout{int(p * 100)}": (NET | OPT, False, None, p) for p in (0.1, 0.25, 0.5, 1.0)},
}
BOTH_LIMITS = {"classic-connected", "classic-new", "network-connected", "network-new", "network+index+mutual-new"}
_world = harness.evaluation_world


@contextlib.contextmanager
def _visible_world(split, connected):
    with _world(split, connected):
        deps.visible_profile = lambda db, uid, viewer: {"career_stage": "postdoc"}
        yield


def prepare(db, split, dial, hidden):
    if dial is not None:
        from agora.modules.matching.models import Answers

        for u in split.candidates:
            db.add(Answers(user_id=u, offers=[], wants=[], levels={}, distance=dial))
        db.flush()
    if hidden:
        from agora.modules.matching import recognition

        for u in sorted(hidden):
            recognition.save(db, u, recognised=False)


def primary_fields(split):
    """Each author's most frequent field label before the cut-off."""
    out = {}
    for u in split.candidates:
        n = defaultdict(int)
        for w in split.pre_works.get(u, []):
            for t in w.get("topics") or []:
                if t.get("field"):
                    n[t["field"]] += 1
        out[u] = max(sorted(n), key=n.get) if n else None
    return out


def run_one(split, keys, name):
    env, connected, dial, share = SYS[name]
    cards, real, old, ready = {}, service.suggestions, deps.own_author_keys, []
    hidden = {u for u in split.candidates if int(hashlib.sha256(u.encode()).hexdigest()[:8], 16) / 2 ** 32 < share}

    def spy(db, uid, limit=10):
        if limit != 10 and not (limit == 20 and name in BOTH_LIMITS):
            return []  # the harness's whole-list pass (MRR) is not needed here and is most of the time
        if not ready:
            ready.append(True)
            prepare(db, split, dial, hidden)
        cards[f"{uid}|{limit}"] = out = real(db, uid, limit=limit)
        return out

    service.suggestions = spy
    if "AGORA_MATCHING_RANKER" in env or "visible" in name:
        harness.evaluation_world = _visible_world
        deps.own_author_keys = lambda db, uid: set(keys.get(uid, ()))
    os.environ.update(env)
    try:
        run = harness.run_production(split, HashingEmbedder(256), split.queries, prior_connected=connected)
    finally:
        for k in env:
            os.environ.pop(k, None)
        service.suggestions, deps.own_author_keys, harness.evaluation_world = real, old, _world
    return run, cards, hidden


def load(path):
    with open(path) as fh:
        return json.load(fh)


def recall(top, pos):
    return len(set(top) & set(pos)) / len(pos)


def main_run(cutoff, path, dest, names):
    ds = load_dataset(path)
    keys = {a.id: set(a.keys) for a in ds.authors}
    sp = temporal_split(ds, cutoff=int(cutoff), horizon=2)
    field = primary_fields(sp)
    out = {"clusters": cluster_labels(sp.queries, [(q, x) for q in sp.queries for x in sp.positives[q]]), "systems": {}}
    for name in names:
        if "mutual" in name and int(cutoff) != 2020:
            continue  # 60 scans per list on SQLite: one cut-off is enough for the identity check
        r, cards, hidden = run_one(sp, keys, name)
        every = [(k.split("|")[0], c) for k, t in cards.items() for c in t]
        out["systems"][name] = {
            "r10": [recall(r.top[q][10], sp.positives[q]) for q in sp.queries],
            "r20": [recall(r.top[q][20], sp.positives[q]) for q in sp.queries] if name in BOTH_LIMITS else [],
            "prior10": [len(set(r.top[q][10]) & sp.prior.get(q, set())) for q in sp.queries],
            "other_field10": [sum(field[u] != field[q] for u in r.top[q][10]) for q in sp.queries],
            "leaks": sum((c["user_id"] in hidden or q in hidden)
                         and (c.get("shelf") in ("known_colleague", "periphery_contact") or "co-author" in c["why"])
                         for q, c in every),
            "opted": [q in hidden for q in sp.queries], "cards": cards}
        print(os.path.basename(path), cutoff, name, round(sum(out["systems"][name]["r10"]) / len(sp.queries), 4), flush=True)
    with open(dest, "w") as fh:
        json.dump(out, fh, sort_keys=True, default=float)


def same(a, b):
    x, y = (load(p)["systems"] for p in (a, b))
    for name in sorted(x.keys() & y.keys()):
        cx, cy = x[name]["cards"], y[name]["cards"]
        assert cx.keys() == cy.keys()
        print(f"{name}: {len(cx)} lists, {sum(map(len, cx.values()))} cards, {sum(cx[k] != cy[k] for k in cx)} lists differ")


def merge(paths):
    rows, clusters, off = defaultdict(lambda: defaultdict(list)), [], 0
    data = []
    for p in paths:  # "a.json+b.json": two runs of the same slice with different systems
        parts = [load(x) for x in p.split("+")]
        data.append({"clusters": parts[0]["clusters"], "systems": {k: v for part in parts for k, v in part["systems"].items()}})
    everywhere = set.intersection(*(set(d["systems"]) for d in data))
    for d in data:
        clusters += [c + off for c in d["clusters"]]
        off += max(d["clusters"]) + 1
        for name, s in ((n, s) for n, s in d["systems"].items() if n in everywhere):
            for k in ("r10", "r20", "prior10", "other_field10", "opted"):
                rows[name][k] += s[k]
            rows[name]["leaks"].append(s["leaks"])
            rows[name]["lists"] += [tuple(c["user_id"] for c in s["cards"][k]) for k in sorted(s["cards"]) if k.endswith("|10")]

    def mean(v):
        return round(sum(v) / len(v), 4) if v else None

    out = {"n_queries": len(clusters), "n_clusters": len(set(clusters))}
    for name, r in rows.items():
        base = ("network-new" if name.startswith("network") else "classic-visible-new") if "-new" in name else None
        paired = base in rows and name != base
        out[name] = {"recall@10": mean(r["r10"]), "recall@20": mean(r["r20"]), "earlier_coauthors_in_top10": mean(r["prior10"]),
                     "other_primary_field_in_top10": mean(r["other_field10"])}
        if paired:
            out[name]["delta_recall@10"] = paired_bootstrap(r["r10"], rows[base]["r10"], 1000, 7, clusters=clusters)
            out[name]["lists_changed"] = sum(a != b for a, b in zip(r["lists"], rows[base]["lists"], strict=True))
        if any(r["opted"]):
            out[name]["claims_involving_opted_out_members"] = sum(r["leaks"])
            for label, want in (("opted_out_viewers", True), ("other_viewers", False)):
                out[name][f"recall@10_{label}"] = mean([v for v, o in zip(r["r10"], r["opted"], strict=True) if o is want])
        print(name, json.dumps(out[name], default=float))
    with open("r-lab9.json", "w") as fh:
        json.dump(out, fh, indent=1, default=float)


if __name__ == "__main__":
    {"run": lambda a: main_run(a[0], a[1], a[2], a[3:]), "same": lambda a: same(*a), "merge": merge}[sys.argv[1]](sys.argv[2:])

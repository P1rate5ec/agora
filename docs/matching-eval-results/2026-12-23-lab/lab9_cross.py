"""How much the distance dial changes the lists: mean label distance (1 - Jaccard of all field labels, what the dial
acts on) between a viewer and their ten people, and the paired difference of the network ranker to classic. Arguments as `lab9.py merge`."""
import sys

import lab9
from agora.modules.matching.evaluation.dataset import load_dataset, temporal_split
from agora.modules.matching.evaluation.metrics import paired_bootstrap

NAMES = [f"{b}-new{d}" for b in ("classic-visible", "network") for d in ("-dial1", "-dial2", "", "-dial4", "-dial5")]
tot, r, cl, off = {n: [] for n in NAMES}, {n: [] for n in NAMES}, [], 0
data_dir = sys.argv[1]
for p in sys.argv[2:]:
    parts = [lab9.load(x) for x in p.split("+")]
    systems = {k: v for d in parts for k, v in d["systems"].items()}
    cut, name = p.split("+")[0].removesuffix(".json").split("-")[-2:]
    sp = temporal_split(load_dataset(f"{data_dir}/{name}-300.json"), cutoff=int(cut), horizon=2)
    lab = {u: {t["field"].lower() for w in sp.pre_works.get(u, [])[:30] for t in w.get("topics") or [] if t.get("field")}
           for u in sp.candidates}
    cl += [c + off for c in parts[0]["clusters"]]
    off += max(parts[0]["clusters"]) + 1
    for n in NAMES:
        r[n] += systems[n]["r10"]
        for k, cards in systems[n]["cards"].items():
            q, lim = k.split("|")
            if lim == "10" and lab[q]:
                tot[n] += [1 - len(lab[q] & lab[c["user_id"]]) / len(lab[q] | lab[c["user_id"]]) for c in cards if lab[c["user_id"]]]
for n in NAMES:
    print(n, "mean label distance in the top 10:", round(sum(tot[n]) / len(tot[n]), 3))
print("network-new minus classic-visible-new:", paired_bootstrap(r["network-new"], r["classic-visible-new"], 1000, 7, clusters=cl))
for a in ("-dial2",):
    print("network-new minus classic-visible-new" + a, paired_bootstrap(r["network-new"], r["classic-visible-new" + a], 1000, 7, clusters=cl))

"""Write the paper texts the 2022 slice needs (title and abstract apart; key = sha256 of "title. abstract")."""
import hashlib, json, sys
from agora.modules.matching.evaluation.dataset import load_dataset, temporal_split
out = {}
for p in sys.argv[3:]:
    ds = load_dataset(p)
    for c in [int(x) for x in sys.argv[2].split(",")]:
        sp = temporal_split(ds, cutoff=c)
        for a in sp.candidates:
            for w in sp.pre_works[a][:30]:
                t, ab = w.get("title") or "", w.get("abstract") or ""
                out[hashlib.sha256(f"{t}. {ab}".encode()).hexdigest()] = [t, ab]
json.dump(out, open(sys.argv[1], "w")); print("papers", len(out))

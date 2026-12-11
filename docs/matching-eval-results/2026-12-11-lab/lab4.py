"""Lab 4: the network ranker measured through the real production path (service.suggestions)."""
import json, os, sys
from collections import defaultdict
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lab import Lab, report
from lab2 import prod_matrix, BASE
from agora.modules.matching import network
from agora.modules.matching.evaluation.dataset import load_dataset

def net_matrix(lab, share):
    os.environ["AGORA_MATCHING_RANKER"] = "network"; old = network.NETWORK_SHARE; network.NETWORK_SHARE = share
    try:
        return prod_matrix(lab)
    finally:
        os.environ.pop("AGORA_MATCHING_RANKER"); network.NETWORK_SHARE = old

cutoffs = [int(c) for c in sys.argv[1].split(",")]
labs, mats = [], defaultdict(list)
res = {}
for p in sys.argv[2:]:
    ds = load_dataset(p); name = p.split("/")[-1]
    sl, sm = [], defaultdict(list)
    for c in cutoffs:
        lab = Lab(ds, c)
        sl.append(lab)
        sm[BASE].append(prod_matrix(lab))
        sm["network ranker, 6 of 10 from the network (default)"].append(net_matrix(lab, 0.6))
        sm["network ranker, network first then words"].append(net_matrix(lab, 1.0))
        print(name, c, flush=True)
    res[name] = report(name, sl, sm, BASE)
    labs += sl
    for k, v in sm.items(): mats[k] += v
res["pooled"] = report("POOLED", labs, mats, BASE)
json.dump(res, open("r-network-ranker.json", "w"), indent=1, default=float)

"""Lab 8: one run of Specter2 (allenai/specter2_base + proximity adapter, Apache-2.0) against today's word
overlap and against nomic, on the 2022 cut-off (the only one with cached per-paper vectors).

    PYTHONPATH=<checkout>/services python lab8.py <specter2.npz> <nomic.npz> <out.json> <dataset.json>...
"""
from __future__ import annotations

import json, sys
import numpy as np

sys.path.insert(0, "/home/user/matchlab")
from lab import Lab, fuse, l2, report  # noqa: E402
from lab2 import BASE, Neural, prod_matrix  # noqa: E402
from agora.modules.matching.evaluation.dataset import load_dataset  # noqa: E402


def mats_for(lab: Lab, nn: Neural, tag: str) -> dict[str, np.ndarray]:
    out, n = {}, len(lab.ids)
    for center in (False, True):
        V = nn.papers(lab, center)
        if V is None:
            raise SystemExit(f"{tag}: vectors missing for some papers")
        A = np.zeros((n, V.shape[1]), dtype=np.float32)
        np.add.at(A, lab.paper_owner_arr, V)
        A = l2(A)
        out[f"{tag}: mean of paper vectors{', centred' if center else ''}"] = A @ A.T
        if center:
            out[f"{tag}: per-paper best match, centred"] = lab.late(V @ V.T)
    return out


def main() -> None:
    s2, nomic, dest, paths = Neural(sys.argv[1], 768), Neural(sys.argv[2], 768), sys.argv[3], sys.argv[4:]
    labs, mats = [], {}
    for p in paths:
        lab = Lab(load_dataset(p), 2022)
        labs.append(lab)
        m = {BASE: prod_matrix(lab), "words, one text per person (tf-idf)": lab.tfidf_concat()}
        m |= mats_for(lab, nomic, "nomic")
        m |= mats_for(lab, s2, "Specter2")
        m["hybrid: tf-idf words + Specter2 mean"] = fuse([m["words, one text per person (tf-idf)"],
                                                          m["Specter2: mean of paper vectors"]])
        for k, v in m.items():
            mats.setdefault(k, []).append(v)
        print(p.split("/")[-1], "queries", len(lab.queries), flush=True)
    words, nom = "words, one text per person (tf-idf)", "nomic: mean of paper vectors"
    res = {"vs_production": report("POOLED, cut-off 2022", labs, mats, BASE),
           "vs_words": report("same, against plain words", labs, mats, words),
           "vs_nomic": report("same, against nomic", labs, mats, nom)}
    json.dump(res, open(dest, "w"), indent=1, default=float)


if __name__ == "__main__":
    main()

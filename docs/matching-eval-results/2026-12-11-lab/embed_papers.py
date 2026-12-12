"""Embed every paper text the lab needs (per paper, not per person) with the production model; cache on disk."""
import hashlib, json, os, sys, time
import numpy as np
from agora.modules.matching.evaluation.dataset import load_dataset, temporal_split
from fastembed import TextEmbedding

out = sys.argv[1]; cutoffs = [int(c) for c in sys.argv[2].split(",")]; paths = sys.argv[3:]
texts = {}
first = set()
for p in paths:
    ds = load_dataset(p)
    for c in cutoffs:
        sp = temporal_split(ds, cutoff=c)
        for a in sp.candidates:
            for w in sp.pre_works[a][:30]:
                t = f"{w.get('title') or ''}. {w.get('abstract') or ''}"
                k = hashlib.sha256(t.encode()).hexdigest(); texts[k] = t
                if c == 2022: first.add(k)
print("unique papers", len(texts), flush=True)
done = {}
if os.path.exists(out):
    z = np.load(out); done = dict(zip(z["keys"].tolist(), z["vecs"]))
todo = [k for k in texts if k not in done]
m = TextEmbedding("nomic-ai/nomic-embed-text-v1.5", cache_dir=os.environ.get("AGORA_EMBEDDING_CACHE_DIR"), threads=4)
tok = m.model.tokenizer; tok.enable_truncation(max_length=512)
t0 = time.time()
todo.sort(key=lambda k: (k not in first, len(texts[k])))
print('priority (2022) left', sum(k in first for k in todo), flush=True)
B = 16
for i in range(0, len(todo), B):
    ks = todo[i:i+B]
    vs = list(m.embed(["clustering: " + texts[k] for k in ks], batch_size=B))
    for k, v in zip(ks, vs): done[k] = np.asarray(v, dtype=np.float32)
    if (i // B) % 50 == 0:
        print(i, len(todo), round(time.time()-t0), flush=True)
        np.savez(out, keys=np.array(list(done)), vecs=np.stack(list(done.values())))
np.savez(out, keys=np.array(list(done)), vecs=np.stack(list(done.values())))
print("done", len(done), round(time.time()-t0), flush=True)

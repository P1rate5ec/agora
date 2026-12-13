"""Embed papers with Specter2 (allenai/specter2_base + the proximity adapter allenai/specter2), as its model card
says: title [SEP] abstract, 512 tokens, first-token vector. Saves often (the container restarts)."""
import json, os, sys, time
import numpy as np, torch
from adapters import AutoAdapterModel
from transformers import AutoTokenizer
src, out = sys.argv[1], sys.argv[2]
texts = json.load(open(src)); done = {}
if os.path.exists(out):
    z = np.load(out); done = dict(zip(z["keys"].tolist(), z["vecs"]))
tok = AutoTokenizer.from_pretrained("allenai/specter2_base")
model = AutoAdapterModel.from_pretrained("allenai/specter2_base")
model.load_adapter("allenai/specter2", source="hf", load_as="proximity", set_active=True)
model.eval(); torch.set_num_threads(4)
todo = sorted((k for k in texts if k not in done), key=lambda k: len(texts[k][1]))
print("todo", len(todo), "done", len(done), flush=True); t0 = time.time(); B = 16
def save(): np.savez(out + ".tmp.npz", keys=np.array(list(done)), vecs=np.stack(list(done.values()))); os.replace(out + ".tmp.npz", out)
with torch.no_grad():
    for i in range(0, len(todo), B):
        ks = todo[i:i + B]
        enc = tok([texts[k][0] + tok.sep_token + texts[k][1] for k in ks], padding=True, truncation=True, max_length=512,
                  return_tensors="pt", return_token_type_ids=False)
        v = model(**enc).last_hidden_state[:, 0, :].numpy().astype(np.float32)
        for k, x in zip(ks, v): done[k] = x
        if (i // B) % 25 == 0: save(); print(i, len(todo), round(time.time() - t0), flush=True)
save(); print("finished", len(done), round(time.time() - t0), flush=True)

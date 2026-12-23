"""The real `mutual.text_view` on the migrated schema, 20,000 made-up members, with and without
AGORA_MATCHING_VECTOR_INDEX. First fill an empty migrated database: `../2026-12-13-lab/index_seed.py <url> 20000`, then
`mutual_index_speed.py <url>` (adds clustered vectors when there are none, as in reverse_speed.py)."""
import os
import statistics
import sys
import time

import numpy as np
import sqlalchemy as sa
from agora.core.db import make_engine, nearest
from agora.modules.matching import mutual
from agora.modules.matching.models import Fingerprint
from sqlalchemy.orm import Session

e = make_engine(sys.argv[1])
rng = np.random.default_rng(7)
with e.begin() as c:
    if c.execute(sa.text("select count(*) from matching_fingerprints where vector is not null")).scalar() == 0:
        ids = [r[0] for r in c.execute(sa.text("select id from matching_fingerprints order by user_id"))]
        n, p = len(ids), 1 / np.arange(1, 201)
        topic = rng.choice(200, size=n, p=p / p.sum())
        X = (rng.normal(size=(200, 256))[topic] + 0.7 * rng.normal(size=(2000, 256))[topic * 10 + rng.integers(0, 10, n)]
             + 0.8 * rng.normal(size=(n, 256)))
        for i in range(0, n, 1000):
            c.execute(sa.text("update matching_fingerprints set vector = cast(:v as vector), public_vector = cast(:v as vector) where id = :id"),
                      [{"id": u, "v": "[" + ",".join(f"{x:.5f}" for x in v) + "]"}
                       for u, v in zip(ids[i:i + 1000], X[i:i + 1000], strict=True)])
with e.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
    c.execute(sa.text("vacuum analyze matching_fingerprints"))
with Session(e) as db:
    everyone = db.execute(sa.select(Fingerprint.user_id).order_by(Fingerprint.user_id)).scalars().all()
    times, shelves, same = {"off": [], "on": []}, {"off": [], "on": []}, 0
    for uid in rng.choice(everyone, 21, replace=False):
        me = db.execute(sa.select(Fingerprint).where(Fingerprint.user_id == str(uid))).scalar_one()
        near = nearest(db, Fingerprint, Fingerprint.vector, me.vector, k=60, where=[Fingerprint.user_id != me.user_id])
        shelf = [fp.user_id for fp, _ in near]
        head = {fp.user_id: fp for fp, _ in near[:mutual.HEAD]}
        for mode in ("off", "on"):
            os.environ[mutual.VECTOR_INDEX_ENV] = mode
            t = time.perf_counter()
            view = mutual.text_view(db, me.user_id, head)
            times[mode].append(time.perf_counter() - t)
            shelves[mode].append(mutual._reorder(shelf, view)[:10])
        db.rollback()
    for mode, ts in times.items():  # the first call warms the cache
        print(f"vector index {mode}: median {statistics.median(ts[1:]) * 1000:.0f} ms, max {max(ts[1:]) * 1000:.0f} ms")
    same = [len(set(a) & set(b)) / 10 for a, b in zip(shelves["off"], shelves["on"], strict=True)]
    exact = sum(a == b for a, b in zip(shelves["off"], shelves["on"], strict=True))
    print(f"{len(everyone)} members, {len(same)} viewers: first ten of the text shelf share {np.mean(same):.3f} of their people, {exact} lists identical")

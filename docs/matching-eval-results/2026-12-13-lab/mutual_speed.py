import random, statistics, sys, time
import sqlalchemy as sa
from sqlalchemy.orm import Session
from agora.core import db as coredb
from agora.modules.matching import mutual
from agora.modules.matching.models import Fingerprint
e = sa.create_engine(sys.argv[1]); rng = random.Random(7)
coredb.PGVECTOR = True  # as agora.core.db.make_engine sets it when the extension exists
with e.begin() as c:
    dim = c.execute(sa.text("select atttypmod from pg_attribute where attrelid='matching_fingerprints'::regclass and attname='vector'")).scalar()
    if c.execute(sa.text("select count(*) from matching_fingerprints where vector is not null")).scalar() == 0:
        ids = [r[0] for r in c.execute(sa.text("select id from matching_fingerprints"))]
        for i in range(0, len(ids), 1000):
            c.execute(sa.text("update matching_fingerprints set vector = cast(:v as vector) where id = :id"),
                      [{"id": x, "v": "[" + ",".join(f"{rng.gauss(0, 1):.4f}" for _ in range(dim)) + "]"} for x in ids[i:i + 1000]])
    idx = [r[0] for r in c.execute(sa.text("select indexdef from pg_indexes where tablename='matching_fingerprints'"))]
print("dim", dim, "vector index:", [i for i in idx if "vector" in i] or "none")
with Session(e) as db:
    fps = db.execute(sa.select(Fingerprint).order_by(Fingerprint.user_id).limit(330)).scalars().all()
    ts = []
    for k in range(10):
        viewer, head = fps[k * 33], {f.user_id: f for f in fps[k * 33 + 1:k * 33 + 31]}
        t = time.perf_counter(); mutual.text_view(db, viewer.user_id, head); ts.append(time.perf_counter() - t)
    print(f"text view of 30 people, 20,000 members: median {statistics.median(ts)*1000:.0f} ms (max {max(ts)*1000:.0f})")

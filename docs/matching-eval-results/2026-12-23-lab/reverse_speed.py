"""Where does the viewer stand among 30 people's nearest members? Ways to answer it on Postgres + pgvector, timed at
20,000 made-up members. `reverse_speed.py <url> <gauss|clustered|file.npz> [members]`. Drops and refills its own table.

gauss: independent random directions (no structure at all: worst case for any index). clustered: made-up members in 200
topics of uneven size, each the mean of a topic direction, a sub-topic direction and noise. file.npz: real vectors.
Viewer and the 30 people are picked as in the ranker: the 30 nearest to the viewer."""
import statistics
import sys
import time

import numpy as np
import psycopg

url, kind, n = sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 20000
rng = np.random.default_rng(7)
D, K, HEAD = 256, 50, 30
if kind == "gauss":
    X = rng.normal(size=(n, D))
elif kind == "clustered":
    p = 1 / np.arange(1, 201)
    topic = rng.choice(200, size=n, p=p / p.sum())
    sub = topic * 10 + rng.integers(0, 10, n)
    X = rng.normal(size=(200, D))[topic] + 0.7 * rng.normal(size=(2000, D))[sub] + 0.8 * rng.normal(size=(n, D))
else:
    z = np.load(kind, allow_pickle=False)
    X = next(z[k] for k in z.files if z[k].ndim == 2)[:n, :D].astype(float)
    n = len(X)
X /= np.linalg.norm(X, axis=1, keepdims=True)
c = psycopg.connect(url, autocommit=True)
c.execute("CREATE EXTENSION IF NOT EXISTS vector")
c.execute("DROP TABLE IF EXISTS rs")
c.execute(f"CREATE TABLE rs (user_id text PRIMARY KEY, pad text, vector vector({D}), public_vector vector({D}))")
with c.cursor().copy("COPY rs FROM STDIN") as cp:
    for i, v in enumerate(X):
        s = "[" + ",".join(f"{x:.6f}" for x in v) + "]"
        cp.write_row((f"u{i:06d}", "x" * 1500, s, s))  # pad: about the JSON columns of a real fingerprint
c.execute("VACUUM ANALYZE rs")
size = lambda r: c.execute("select pg_size_pretty(pg_total_relation_size(%s::regclass))", (r,)).fetchone()[0]

viewers = rng.choice(n, 20, replace=False)
S = X[viewers] @ X.T
heads = [[int(j) for j in np.argsort(-S[a]) if j != v][:HEAD] for a, v in enumerate(viewers)]
uid = lambda i: f"u{i:06d}"
lit = lambda i: "[" + ",".join(f"{x:.6f}" for x in X[i]) + "]"


def truth(v, h):
    s = X @ X[h]
    r = int((np.delete(s, h) > s[v] + 1e-12).sum())
    return r if r < K else None


T = [{h: truth(v, h) for h in hs} for v, hs in zip(viewers, heads)]


def loop(v, hs):  # the code of 2026-12-13: one top-50 query per person
    out = {}
    for h in hs:
        ids = [r[0] for r in c.execute("SELECT user_id FROM rs WHERE vector IS NOT NULL AND user_id != %s "
                                       "ORDER BY vector <=> %s::vector LIMIT 50", (uid(h), lit(h)))]
        out[h] = ids.index(uid(v)) if uid(v) in ids else None
    return out


def count(v, hs):  # exact, one query: how many members are nearer to the person than the viewer is
    rows = c.execute("""SELECT h.user_id, (SELECT count(*) FROM rs f WHERE f.user_id != h.user_id
        AND (f.vector <=> h.vector) < (h.vector <=> %s::vector)) FROM rs h WHERE h.user_id = ANY(%s)""",
                     (lit(v), [uid(h) for h in hs]))
    return {int(u[1:]): (r if r < K else None) for u, r in rows}


def lateral(v, hs):  # top 50 of each person through the expression index, one query
    rows = c.execute(f"""SELECT h.user_id, near.ids FROM rs h, LATERAL (SELECT array_agg(user_id) ids FROM (
        SELECT f.user_id FROM rs f ORDER BY f.vector::halfvec({D}) <=> h.vector::halfvec({D}) LIMIT 51) x) near
        WHERE h.user_id = ANY(%s)""", ([uid(h) for h in hs],))
    out = {}
    for u, ids in rows:
        ids = [x for x in ids if x != u][:K]
        out[int(u[1:])] = ids.index(uid(v)) if uid(v) in ids else None
    return out


def measure(name, fn):
    ts, hit, tot, diff = [], 0, 0, []
    fn(viewers[0], heads[0])
    for v, hs, t in zip(viewers, heads, T):
        a = time.perf_counter(); got = fn(v, hs); ts.append(time.perf_counter() - a)
        for h in hs:
            tot += 1
            hit += (got.get(h) is None) == (t[h] is None)
            if got.get(h) is not None and t[h] is not None:
                diff.append(abs(got[h] - t[h]))
    print(f"  {name}: median {statistics.median(ts) * 1000:.0f} ms, max {max(ts) * 1000:.0f} ms; same in/out of the "
          f"top 50: {hit / tot:.3f}; mean place error {np.mean(diff) if diff else 0:.2f}")


print(f"{kind}: {n} members, table {size('rs')}; viewer in the person's top 50: "
      f"{np.mean([x is not None for t in T for x in t.values()]):.2f}")
measure("one query per person (as built 2026-12-13)", loop)
measure("one counting query, exact, no index", count)
a = time.perf_counter()
c.execute(f"CREATE INDEX rs_hnsw ON rs USING hnsw ((vector::halfvec({D})) halfvec_cosine_ops)")
print(f"  index built in {time.perf_counter() - a:.0f} s, {size('rs_hnsw')}")
for ef in (60, 100, 200, 400):
    c.execute(f"SET hnsw.ef_search = {ef}")
    measure(f"index, ef_search {ef}", lateral)
plan = "\n".join(r[0] for r in c.execute("EXPLAIN SELECT * FROM rs WHERE vector IS NOT NULL ORDER BY vector <=> %s::vector LIMIT 60", (lit(0),)))
print("  the ordinary nearest() query uses the index:", "rs_hnsw" in plan)
c.execute("SET hnsw.ef_search = 100")
ts = []
for i in range(200):
    a = time.perf_counter()
    c.execute("UPDATE rs SET vector = %s::vector WHERE user_id = %s", (lit((i * 7) % n), uid(i)))
    ts.append(time.perf_counter() - a)
print(f"  one fingerprint update with the index: median {statistics.median(ts) * 1000:.1f} ms")

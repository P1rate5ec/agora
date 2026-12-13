import statistics, sys, time
import sqlalchemy as sa
from sqlalchemy.orm import Session
from agora.modules.matching import coauthor_index, network
from agora.modules.matching.models import Fingerprint
e = sa.create_engine(sys.argv[1])
with Session(e) as db:
    n = db.execute(sa.text("select count(*) from matching_fingerprints")).scalar()
    viewers = db.execute(sa.select(Fingerprint).order_by(Fingerprint.user_id).limit(200)).scalars().all()[::10]
    ts, ti, same = [], [], True
    for v in viewers:
        own = {"a17"}
        t = time.perf_counter(); a = network.network_candidates(db, v, {v.user_id}, own); ts.append(time.perf_counter() - t)
        t = time.perf_counter(); b = coauthor_index.candidates(db, v, {v.user_id}, own); ti.append(time.perf_counter() - t)
        same &= (a[1] == b[1] and a[2] == b[2] and a[0].keys() == b[0].keys() and all(abs(a[0][k] - b[0][k]) < 1e-9 for k in a[0]))
    t = time.perf_counter(); m = coauthor_index.hub_mass(db, list(a[0])[:30]); th = time.perf_counter() - t
    print(f"members {n}, viewers {len(viewers)}, candidates per viewer ~{len(a[0])}; scan median {statistics.median(ts)*1000:.0f} ms (max {max(ts)*1000:.0f}); "
          f"index median {statistics.median(ti)*1000:.0f} ms (max {max(ti)*1000:.0f}); same answers: {same}; hub weight for 30 people {th*1000:.0f} ms")

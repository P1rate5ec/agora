"""How long the job behind "new people fit your work" takes (matching/newfit.py) on Postgres + pgvector.

On an empty migrated database: `new_fit_speed.py <url> [members=5000] [new=250]`. Everyone is made up. Members sit in 200 uneven
topics (vectors as in reverse_speed.py), each with fields, methods, topics, about 20 co-author keys and an author
identity; every one of them wants the notice and is due at once (the worst case: in real life they are spread over the
week). `new` of them became ready in the last week."""
import collections
import os
import random
import statistics
import sys
import time
from datetime import timedelta

os.environ["AGORA_MATCHING_NEW_FIT"] = "on"
os.environ["AGORA_DATABASE_URL"] = sys.argv[1]
import numpy as np
import sqlalchemy as sa
from agora.core import db as core_db
from agora.core.ids import utcnow
from agora.core.models import User
from agora.jobs import JOB_SESSION_KEY, JobContext
from agora.main import load_modules
from agora.modules.matching import newfit
from agora.modules.matching.models import CoauthorKey, Fingerprint, NewFit
from agora.modules.notifications.models import NotificationItem
from agora.modules.profile.models import Profile

N = int(sys.argv[2]) if len(sys.argv) > 2 else 5000
NEW = int(sys.argv[3]) if len(sys.argv) > 3 else 250
load_modules()
newfit.RUN_SECONDS = 1e9  # measure whole batches; the job itself stops after this many seconds
engine = core_db.get_engine()
now = utcnow()


def seed() -> None:
    rng, pick = np.random.default_rng(7), random.Random(7)
    p = 1 / np.arange(1, 201)
    topic = rng.choice(200, size=N, p=p / p.sum())
    x = (rng.normal(size=(200, 256))[topic] + 0.7 * rng.normal(size=(2000, 256))[topic * 10 + rng.integers(0, 10, N)]
         + 0.8 * rng.normal(size=(N, 256)))
    new = set(rng.choice(N, NEW, replace=False).tolist())
    old, week = now - timedelta(days=90), now - timedelta(days=8)
    users, prints, profiles, wants, keys = [], [], [], [], []
    for i in range(N):
        uid, t = f"u{i:05d}", int(topic[i])
        fields, methods = [f"field {t % 25}"], [f"method {t}-{pick.randrange(6)}", f"method {pick.randrange(300)}"]
        orcid = f"0000-0009-{i // 10000:04d}-{i % 10000:04d}"
        # Co-authors come from the member's topic, so people in one topic share some.
        co = sorted({f"https://openalex.org/A{t}-{min(int(pick.paretovariate(0.6)), 400)}" for _ in range(20)})
        users.append({"id": uid, "display_name": f"Member {i}", "email": f"{uid}@example.org", "status": "active", "orcid": orcid,
                      "adult_confirmed": True, "age_checked": True})
        profiles.append({"user_id": uid, "display_name": f"Member {i}", "bio": "x", "fields": fields, "methods": methods,
                         "visibility": {"fields": "public", "methods": "public"}})
        prints.append({"user_id": uid, "vector": x[i].tolist(), "public_vector": x[i].tolist(), "index_version": 4,
                       "fields": fields, "methods": methods, "topics": [f"topic {t}"], "keywords": [], "coauthors": co,
                       "needs": [], "goals": ["collaborator"], "languages": ["en"], "n_works": 5,
                       "ready_at": now - timedelta(days=2) if i in new else old})
        wants.append({"user_id": uid, "wanted": True, "since": week, "looked_at": week})
        keys += [{"user_id": uid, "key": k, "norm": k.lower()} for k in co]
    with sa.orm.Session(engine) as db:
        for model, rows in ((User, users), (Profile, profiles), (Fingerprint, prints), (NewFit, wants), (CoauthorKey, keys)):
            db.execute(sa.insert(model), rows)
        db.commit()
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
        c.execute(sa.text("vacuum analyze"))


def run_all(label: str, env: dict[str, str], runs: int | None = None) -> None:
    os.environ.update(env)
    with sa.orm.Session(engine) as db:
        db.execute(sa.update(NewFit).values(looked_at=now - timedelta(days=8), since=now - timedelta(days=8), notified_at=None))
        db.execute(sa.delete(NotificationItem))
        db.commit()
    times, looked, told, queries = [], 0, 0, collections.Counter()

    @sa.event.listens_for(engine, "before_cursor_execute")
    def count(*_a: object) -> None:
        queries["n"] += 1

    while runs is None or len(times) < runs:
        with core_db.session_factory()() as db:
            db.info[JOB_SESSION_KEY] = JobContext("matching.new_fit")  # commit per member, as in the worker
            t = time.perf_counter()
            out = newfit.run(db, now=now)
            db.commit()
        if not out["looked"]:
            break
        times.append(time.perf_counter() - t)
        looked, told = looked + out["looked"], told + out["told"]
    sa.event.remove(engine, "before_cursor_execute", count)
    print(f"{label}: {looked} members in {len(times)} runs of at most {newfit.BATCH}: median run {statistics.median(times):.1f} s, "
          f"longest {max(times):.1f} s, all {sum(times):.0f} s; {sum(times) / looked * 1000:.0f} ms and "
          f"{queries['n'] / looked:.0f} queries per member; {told} told", flush=True)


if __name__ == "__main__":
    with engine.connect() as c:
        empty = not c.execute(sa.text("select count(*) from users")).scalar()
    if empty:
        seed()
    classic = {"AGORA_MATCHING_RANKER": "classic"}
    run_all("classic ranker", classic)
    run_all("network ranker, co-author index", {"AGORA_MATCHING_RANKER": "network", "AGORA_MATCHING_COAUTHOR_INDEX": "on"}, runs=2)
    run_all("network ranker, scan", {"AGORA_MATCHING_RANKER": "network", "AGORA_MATCHING_COAUTHOR_INDEX": "off"}, runs=1)
    with engine.begin() as c:  # a quiet week: two new people on the whole server
        c.execute(sa.text("update matching_fingerprints set ready_at = :o where user_id not in "
                          "(select user_id from matching_fingerprints where ready_at > :w order by user_id limit 2)"),
                  {"o": now - timedelta(days=90), "w": now - timedelta(days=7)})
    run_all("quiet week (two new people), classic", classic)

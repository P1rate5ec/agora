"""What the periodic jobs cost on a (local, throwaway) database: how many run with the current AGORA_FEATURES_ENABLED,
seconds and statements per run, and the sum per minute at each job's own interval. Every job runs twice; the second,
"nothing new to do" run is the one that repeats all day.

    PYTHONPATH=services:scripts/load AGORA_ENV=dev AGORA_FEATURES_ENABLED=launch AGORA_DATABASE_URL=postgresql+psycopg://... \\
      python scripts/load/worker_cost.py [--top 15]
"""
from __future__ import annotations

import argparse
import logging
import time
from datetime import timedelta
from urllib.parse import urlsplit


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--top", type=int, default=15)
    a = ap.parse_args()
    from sqlalchemy import event

    from agora import worker
    from agora.core import release
    from agora.core.config import get_settings
    from agora.core.db import get_engine
    from agora.core.ids import utcnow
    from agora.jobs import all_jobs
    from agora.main import load_modules

    if urlsplit(get_settings().database_url).hostname not in ("127.0.0.1", "localhost"):
        raise SystemExit("worker_cost only runs jobs on a database on this machine")
    logging.basicConfig(level=logging.ERROR)
    load_modules()
    import engines

    engines.install()
    statements = [0]
    event.listen(get_engine(), "before_cursor_execute", lambda *_a: statements.__setitem__(0, statements[0] + 1))
    jobs = all_jobs()
    runs = [j for j in jobs if j.available and release.job_allowed(j)]
    now, rows = utcnow(), []
    for job in runs:
        cost = []
        for n in (1, 2):
            statements[0], t0, c0 = 0, time.perf_counter(), time.thread_time()
            status = worker.run_job(job, now + timedelta(seconds=n * (job.interval + 1)), "cost")
            cost.append((time.perf_counter() - t0, time.thread_time() - c0, statements[0], status))
        rows.append((job, *cost))
    rows.sort(key=lambda r: -r[2][0] / r[0].interval)
    print(f"{len(jobs)} jobs in the code, {len(runs)} run with these features")
    print(f"per minute, all of them: {sum(60 / j.interval for j, *_ in rows):.1f} runs, "
          f"{sum(c[0] * 60 / j.interval for j, _, c in rows):.2f} s of worker time, "
          f"{sum(c[1] * 60 / j.interval for j, _, c in rows):.2f} s of Python CPU, "
          f"{sum(c[2] * 60 / j.interval for j, _, c in rows):.0f} statements")
    print(f"first run of every job, one after another: {sum(f[0] for _, f, _ in rows):.1f} s")
    for j, first, again in rows[: a.top]:
        print(f"  {j.name:44s} every {j.interval:6d} s  first {first[0] * 1000:8.0f} ms  again {again[0] * 1000:8.0f} ms "
              f"{again[2]:5d} statements  {again[3]}")
    failed = [j.name for j, first, again in rows if "error" in (first[3], again[3])]
    if failed:
        print("failed:", ", ".join(failed))
    idle = worker.run_pass(now + timedelta(seconds=1), "cost", runs)
    statements[0], t0 = 0, time.perf_counter()
    worker.run_pass(now + timedelta(seconds=1), "cost", runs)
    print(f"a pass with nothing due ({len(idle)} jobs): {(time.perf_counter() - t0) * 1000:.0f} ms, {statements[0]} statements")


if __name__ == "__main__":
    main()

"""Count the database statements, engine calls and time behind every call of every main screen (screens.py), in process.

    PYTHONPATH=services:scripts/load AGORA_ENV=dev AGORA_DEV_AUTH=1 AGORA_FEATURES_ENABLED=launch \\
      AGORA_DATABASE_URL=postgresql+psycopg://... python scripts/load/measure.py --rounds 5 [--slow 20] [--only discover]

`first` is the first call after the start (nothing loaded or compiled yet), the other times are medians over members.
`db` is time inside the database driver, `cpu` this process's own processor time (what limits a small server).
`--slow N` prints the statements that took longer than N ms, `--repeat` the statements sent more than twice in a call.
"""
from __future__ import annotations

import argparse
import json
import random
import re
import statistics
import time
from collections import Counter
from pathlib import Path

from screens import SCREENS
from sqlalchemy import event


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--users-file", default="/tmp/agora-load-users.json")
    ap.add_argument("--rounds", type=int, default=5)
    ap.add_argument("--only", default="")
    ap.add_argument("--slow", type=float, default=0)
    ap.add_argument("--repeat", action="store_true")
    ap.add_argument("--json", default="")
    a = ap.parse_args()

    t0 = time.perf_counter()
    import engines
    from fastapi.testclient import TestClient
    from sqlalchemy import select

    from agora.core.db import get_engine, session_factory
    from agora.core.models import GroupMember
    from agora.main import create_app

    app = create_app()
    print(f"app built in {time.perf_counter() - t0:.2f} s ({len(app.state.modules)} modules)")
    engines.install()
    engine = get_engine()
    log: list[tuple[str, float]] = []

    @event.listens_for(engine, "before_cursor_execute")
    def _before(conn, cursor, statement, parameters, context, executemany):
        conn.info["t"] = time.perf_counter()

    @event.listens_for(engine, "after_cursor_execute")
    def _after(conn, cursor, statement, parameters, context, executemany):
        log.append((statement, (time.perf_counter() - conn.info["t"]) * 1000))

    users = json.loads(Path(a.users_file).read_text())
    rnd = random.Random(5)
    out: dict[str, dict] = {}
    with TestClient(app) as c, session_factory()() as db:
        from agora.modules.questions.models import Question

        questions = list(db.scalars(select(Question.id).limit(50)))
        for screen, paths in SCREENS.items():
            if a.only and screen not in a.only.split(","):
                continue
            print(f"\n{screen}")
            for path in paths:
                rows = []
                for n in range(a.rounds + 1):
                    me, other = rnd.sample(users, 2)
                    group = db.scalar(select(GroupMember.group_id).where(GroupMember.user_id == me).limit(1))
                    db.rollback()
                    url = path.format(me=me, other=other, group=group, question=rnd.choice(questions), word="protein",
                                      ids=",".join(rnd.sample(users, 20)))
                    log.clear()
                    engines.CALLS.clear()
                    w, p = time.perf_counter(), time.process_time()
                    r = c.get(url, headers={"Authorization": f"Bearer dev:{me}"})
                    rows.append({"ms": (time.perf_counter() - w) * 1000, "cpu": (time.process_time() - p) * 1000, "q": len(log),
                                 "db": sum(t for _, t in log), "engine": sum(engines.CALLS.values()), "code": r.status_code,
                                 "kb": len(r.content) / 1024})
                    if n == a.rounds:
                        _detail(log, a.slow, a.repeat)
                rest = rows[1:]
                med = {k: round(statistics.median(x[k] for x in rest), 1) for k in ("ms", "cpu", "q", "db", "engine", "kb")}
                codes = sorted({x["code"] for x in rows})
                print(f"  {path[:58]:58s} q={med['q']:5.0f} max={max(x['q'] for x in rows):4d} engine={med['engine']:3.0f} "
                      f"{med['ms']:7.1f} ms db={med['db']:7.1f} cpu={med['cpu']:6.1f} first={rows[0]['ms']:7.1f} "
                      f"{med['kb']:6.1f} KB {codes}")
                out[path] = {"screen": screen, **med, "first": round(rows[0]["ms"], 1), "codes": codes}
    if a.json:
        Path(a.json).write_text(json.dumps(out, indent=1))


def _detail(log: list[tuple[str, float]], slow: float, repeat: bool) -> None:
    short = lambda s: re.sub(r"SELECT .*? FROM", "SELECT .. FROM", " ".join(s.split()))[:230]
    if slow:
        for s, ms in log:
            if ms >= slow:
                print(f"    {ms:7.1f} ms  {short(s)}")
    if repeat:
        for s, n in Counter(short(s) for s, _ in log).most_common(8):
            if n > 2:
                print(f"    x{n}  {s}")


if __name__ == "__main__":
    main()

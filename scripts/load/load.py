"""Closed-loop load test of the main member flows against a running Agora API with dev auth (never production).

Each virtual user is a seeded member (scripts/load/seed.py) that loops over a weighted mix of member reads and an
occasional connect request, back to back, for --seconds. Reports p50/p95/p99, throughput and errors per endpoint and
per concurrency level, and writes JSON to --json.

    python scripts/load/load.py --api http://127.0.0.1:8000 --levels 1,10,50,100,200 --seconds 30
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import time
from collections import defaultdict
from pathlib import Path

import httpx

# (name, method, path, weight). {other} = another seeded member.
MIX = [
    ("profile.me", "GET", "/v1/profile/me", 3),
    ("profile.other", "GET", "/v1/profile/{other}", 2),
    ("matching.suggestions", "GET", "/v1/matching/suggestions?limit=10", 4),
    ("feed.home", "GET", "/v1/feed/home", 3),
    ("groups.list", "GET", "/v1/groups", 2),
    ("requests.create", "POST", "/v1/requests", 1),
]


def pct(xs: list[float], p: float) -> float:
    if not xs:
        return float("nan")
    xs = sorted(xs)
    k = min(len(xs) - 1, max(0, round(p / 100 * (len(xs) - 1))))
    return xs[k]


async def run_level(api: str, users: list[str], conc: int, seconds: float, timeout: float) -> dict:
    lat: dict[str, list[float]] = defaultdict(list)
    codes: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    names = [m[0] for m in MIX for _ in range(m[3])]
    spec = {m[0]: m for m in MIX}
    stop = time.monotonic() + seconds
    limits = httpx.Limits(max_connections=conc + 10, max_keepalive_connections=conc + 10)

    async with httpx.AsyncClient(base_url=api, timeout=timeout, limits=limits) as c:
        async def vu(i: int) -> None:
            rnd = random.Random(i * 1000 + conc)
            me = users[(i * 37 + conc * 11) % len(users)]
            h = {"Authorization": f"Bearer dev:{me}"}
            while time.monotonic() < stop:
                name = rnd.choice(names)
                _, method, path, _ = spec[name]
                other = rnd.choice(users)
                while other == me:
                    other = rnd.choice(users)
                kw = {}
                if name == "requests.create":
                    kw["json"] = {"to_user_id": other, "note": "Load test: would love to compare notes."}
                t0 = time.perf_counter()
                try:
                    r = await c.request(method, path.format(other=other), headers=h, **kw)
                    code = str(r.status_code)
                except httpx.TimeoutException:
                    code = "timeout"
                except httpx.HTTPError as e:
                    code = type(e).__name__
                dt = (time.perf_counter() - t0) * 1000
                lat[name].append(dt)
                codes[name][code] += 1

        t_start = time.monotonic()
        await asyncio.gather(*(vu(i) for i in range(conc)))
        wall = time.monotonic() - t_start

    out = {"concurrency": conc, "seconds": round(wall, 1), "load1": os.getloadavg()[0], "endpoints": {}}
    total = errs = 0
    for name in spec:
        xs = lat.get(name, [])
        n = len(xs)
        # 409/400 on requests.create = duplicate/pending pair, an expected business answer, not a failure.
        bad = sum(v for k, v in codes[name].items()
                  if not k.isdigit() or int(k) >= 500 or int(k) == 429 or (int(k) >= 400 and name != "requests.create"))
        total += n
        errs += bad
        out["endpoints"][name] = {
            "n": n, "rps": round(n / wall, 1), "p50": round(pct(xs, 50), 1), "p95": round(pct(xs, 95), 1),
            "p99": round(pct(xs, 99), 1), "max": round(max(xs), 1) if xs else None,
            "err_rate": round(bad / n, 4) if n else None, "codes": dict(codes[name]),
        }
    all_x = [x for v in lat.values() for x in v]
    out["all"] = {"n": total, "rps": round(total / wall, 1), "p50": round(pct(all_x, 50), 1),
                  "p95": round(pct(all_x, 95), 1), "p99": round(pct(all_x, 99), 1),
                  "err_rate": round(errs / total, 4) if total else None}
    return out


def show(res: dict) -> None:
    a = res["all"]
    print(f"\n== {res['concurrency']} users, {res['seconds']}s, load1={res['load1']:.1f}: {a['rps']} req/s, "
          f"p50 {a['p50']} p95 {a['p95']} p99 {a['p99']} ms, errors {a['err_rate']:.2%}")
    for name, e in res["endpoints"].items():
        print(f"  {name:22s} n={e['n']:6d} {e['rps']:7.1f}/s p50 {e['p50']:8.1f} p95 {e['p95']:8.1f} "
              f"p99 {e['p99']:8.1f} err {e['err_rate'] if e['err_rate'] is not None else '-'} {e['codes']}")


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://127.0.0.1:8000")
    ap.add_argument("--users-file", default="/tmp/agora-load-users.json")
    ap.add_argument("--levels", default="1,10,50,100,200")
    ap.add_argument("--seconds", type=float, default=30)
    ap.add_argument("--timeout", type=float, default=30)
    ap.add_argument("--json", default="")
    ap.add_argument("--label", default="")
    a = ap.parse_args()
    users = json.loads(Path(a.users_file).read_text())
    results = []
    for lvl in [int(x) for x in a.levels.split(",")]:
        res = await run_level(a.api, users, lvl, a.seconds, a.timeout)
        res["label"] = a.label
        show(res)
        results.append(res)
        await asyncio.sleep(3)
    if a.json:
        Path(a.json).write_text(json.dumps(results, indent=1))


if __name__ == "__main__":
    asyncio.run(main())

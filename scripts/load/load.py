"""Closed-loop load test of the main member flows against a running Agora API with dev auth (never production).

Each virtual user is a seeded member (scripts/load/seed.py) that loops over a weighted mix of member reads and an
occasional connect request, back to back, for --seconds. Reports p50/p95/p99, throughput and errors per endpoint and
per concurrency level, and writes JSON to --json.

    python scripts/load/load.py --api http://127.0.0.1:8000 --levels 1,10,50,100,200 --seconds 30

With --screens each virtual user behaves like a person instead: opens a screen (all its calls at once, as the web app
does; scripts/load/screens.py), reads for about --think seconds, opens the next. The level is then the number of members
using the app at the same moment, and "screen" is the time until the last call of a screen has answered.

    python scripts/load/load.py --api http://127.0.0.1:21180 --screens --think 12 --levels 50,100,200 --seconds 45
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
from typing import Any

import httpx
from screens import BOOT, SCREENS, SHELL, WEIGHTS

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


async def run_screens(api: str, users: list[str], members: int, seconds: float, timeout: float, think: float) -> dict:
    """`members` people using the app at once. Calls in the first `think` seconds (everyone arriving) are not counted."""
    lat: dict[str, list[float]] = defaultdict(list)
    codes: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    names, weights = list(WEIGHTS), list(WEIGHTS.values())
    begin = time.monotonic()
    stop, count_from = begin + think + seconds, begin + think
    limits = httpx.Limits(max_connections=members * 6, max_keepalive_connections=members * 6)
    async with httpx.AsyncClient(base_url=api, timeout=timeout, limits=limits) as c:
        async def call(path: str, fill: dict[str, str], headers: dict[str, str]) -> Any:
            t0 = time.perf_counter()
            body = None
            try:
                resp = await c.get(path.format(**fill), headers=headers)
                code, body = str(resp.status_code), resp
            except httpx.TimeoutException:
                code = "timeout"
            except httpx.HTTPError as e:
                code = type(e).__name__
            if time.monotonic() >= count_from:
                lat[path].append((time.perf_counter() - t0) * 1000)
                codes[path][code] += 1
            return body

        async def person(i: int) -> None:
            rnd = random.Random(i * 1000 + members)
            me = users[(i * 37 + members * 11) % len(users)]
            h = {"Authorization": f"Bearer dev:{me}"}
            await asyncio.sleep(rnd.random() * think)  # people do not arrive in the same second
            fill = {"me": me, "group": "", "question": "", "word": ""}
            mine, asked = await call("/v1/groups", fill, h), await call("/v1/questions?limit=20", fill, h)
            groups = [g["id"] for g in mine.json()] if mine is not None and mine.status_code == 200 else []
            questions = [q["id"] for q in asked.json()["questions"]] if asked is not None and asked.status_code == 200 else []
            await asyncio.gather(*(call(p, fill, h) for p in BOOT))
            while time.monotonic() < stop:
                name = rnd.choices(names, weights)[0]
                fill |= {"other": rnd.choice(users), "ids": ",".join(rnd.sample(users, 20)),
                         "group": rnd.choice(groups or ["none"]), "question": rnd.choice(questions or ["none"]),
                         "word": rnd.choice(["learning", "protein", "imaging", "climate", "member"])}
                t0 = time.perf_counter()
                await asyncio.gather(*(call(p, dict(fill), h) for p in [*SHELL, *SCREENS[name]]))
                if time.monotonic() >= count_from:
                    lat[f"screen {name}"].append((time.perf_counter() - t0) * 1000)
                await asyncio.sleep(rnd.uniform(0.5, 1.5) * think)

        await asyncio.gather(*(person(i) for i in range(members)))
    wall = time.monotonic() - count_from
    ends = {}
    for name, xs in sorted(lat.items()):
        bad = sum(v for k, v in codes[name].items() if k != "200")
        ends[name] = {"n": len(xs), "rps": round(len(xs) / wall, 1), "p50": round(pct(xs, 50), 1), "p95": round(pct(xs, 95), 1),
                      "p99": round(pct(xs, 99), 1), "max": round(max(xs), 1), "err_rate": round(bad / len(xs), 4),
                      "codes": dict(codes[name])}
    calls = [x for name, xs in lat.items() if not name.startswith("screen ") for x in xs]
    shown = [x for name, xs in lat.items() if name.startswith("screen ") for x in xs]
    bad = sum(v for by in codes.values() for k, v in by.items() if k != "200")
    return {"concurrency": members, "seconds": round(wall, 1), "load1": os.getloadavg()[0], "endpoints": ends,
            "screens": {"n": len(shown), "p50": round(pct(shown, 50), 1), "p95": round(pct(shown, 95), 1)},
            "all": {"n": len(calls), "rps": round(len(calls) / wall, 1), "p50": round(pct(calls, 50), 1),
                    "p95": round(pct(calls, 95), 1), "p99": round(pct(calls, 99), 1),
                    "err_rate": round(bad / max(1, len(calls)), 4)}}


def show(res: dict) -> None:
    a = res["all"]
    print(f"\n== {res['concurrency']} users, {res['seconds']}s, load1={res['load1']:.1f}: {a['rps']} req/s, "
          f"p50 {a['p50']} p95 {a['p95']} p99 {a['p99']} ms, errors {a['err_rate']:.2%}")
    if "screens" in res:
        print(f"  whole screens: n={res['screens']['n']} p50 {res['screens']['p50']} p95 {res['screens']['p95']} ms")
    for name, e in res["endpoints"].items():
        print(f"  {name[:44]:44s} n={e['n']:6d} {e['rps']:7.1f}/s p50 {e['p50']:8.1f} p95 {e['p95']:8.1f} "
              f"p99 {e['p99']:8.1f} err {e['err_rate'] if e['err_rate'] is not None else '-'} {e['codes']}")


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://127.0.0.1:8000")
    ap.add_argument("--users-file", default="/tmp/agora-load-users.json")
    ap.add_argument("--levels", default="1,10,50,100,200")
    ap.add_argument("--seconds", type=float, default=30)
    ap.add_argument("--screens", action="store_true", help="people opening screens instead of back-to-back calls")
    ap.add_argument("--think", type=float, default=12, help="with --screens: mean seconds between two screens")
    ap.add_argument("--timeout", type=float, default=30)
    ap.add_argument("--json", default="")
    ap.add_argument("--label", default="")
    a = ap.parse_args()
    users = json.loads(Path(a.users_file).read_text())
    results = []
    for lvl in [int(x) for x in a.levels.split(",")]:
        res = (await run_screens(a.api, users, lvl, a.seconds, a.timeout, a.think) if a.screens
               else await run_level(a.api, users, lvl, a.seconds, a.timeout))
        res["label"] = a.label
        show(res)
        results.append(res)
        await asyncio.sleep(3)
    if a.json:
        Path(a.json).write_text(json.dumps(results, indent=1))


if __name__ == "__main__":
    asyncio.run(main())

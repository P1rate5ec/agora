"""Seed a dev Agora database with N members (age-checked, with research profiles), a few groups and feed posts, for the
load test (scripts/load/load.py). Dev/test databases only: it writes users directly, then fills profiles through the
running API with dev tokens so the normal events (fingerprint refresh) run.

    PYTHONPATH=services AGORA_DATABASE_URL=... python scripts/load/seed.py --api http://127.0.0.1:8000 --users 500

Writes the member ids to --out (JSON) for load.py.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import random
from pathlib import Path

import httpx

TAXONOMY = Path(__file__).resolve().parents[2] / "services/agora/modules/profile/data/taxonomy.json"


def make_users(n: int, prefix: str) -> list[str]:
    from agora.core.db import session_factory
    from agora.core.models import User

    ids = []
    with session_factory()() as db:
        for i in range(n):
            uid = f"{prefix}{i:05d}"
            if db.get(User, uid) is None:
                db.add(User(id=uid, display_name=f"Load Member {i}", email=f"{uid}@example.org",
                            zulip_user_id=f"z{uid}", mastodon_account_id=f"m{uid}",
                            adult_confirmed=True, age_checked=True))
            ids.append(uid)
        db.commit()
    return ids


async def fill(api: str, ids: list[str], groups: int, posts: int, conc: int = 8) -> None:  # conc 1 on SQLite
    tax = json.loads(TAXONOMY.read_text())
    from agora.modules.profile.stages import STAGES

    stages = list(STAGES)
    rnd = random.Random(7)
    sem = asyncio.Semaphore(conc)
    errors: list[str] = []

    async with httpx.AsyncClient(base_url=api, timeout=60) as c:
        async def one(uid: str) -> None:
            body = {
                "display_name": f"Load Member {uid[-5:]}",
                "bio": "I work on " + ", ".join(rnd.sample(tax["topics"], 2)) + " using "
                       + ", ".join(rnd.sample(tax["methods"], 2)) + ".",
                "fields": rnd.sample(tax["fields"], 2),
                "methods": rnd.sample(tax["methods"], 3),
                "topics": rnd.sample(tax["topics"], 3),
                "career_stage": rnd.choice(stages),
                "goals": rnd.sample(tax["goals"], 2),
                "languages": ["English"],
                "open_questions": ["How do we make " + rnd.choice(tax["topics"]).lower() + " results reproducible?"],
            }
            async with sem:
                try:
                    r = await c.patch("/v1/profile/me", json=body, headers={"Authorization": f"Bearer dev:{uid}"})
                except httpx.HTTPError as e:
                    errors.append(f"profile {uid}: {type(e).__name__}")
                    return
                if r.status_code >= 400:
                    errors.append(f"profile {uid}: {r.status_code} {r.text[:120]}")

        await asyncio.gather(*(one(u) for u in ids))
        for g in range(groups):
            owner = ids[g % len(ids)]
            r = await c.post("/v1/groups", json={"name": f"Load group {g}", "description": "Seeded for load tests"},
                             headers={"Authorization": f"Bearer dev:{owner}"})
            if r.status_code >= 400:
                errors.append(f"group {g}: {r.status_code} {r.text[:200]}")
        for p in range(posts):
            author = ids[(p * 7) % len(ids)]
            r = await c.post("/v1/feed/posts", json={"text": f"Seed post {p}: notes on {rnd.choice(tax['topics'])}"},
                             headers={"Authorization": f"Bearer dev:{author}"})
            if r.status_code >= 400:
                errors.append(f"post {p}: {r.status_code} {r.text[:200]}")
    print(f"seeded {len(ids)} members, {groups} groups, {posts} posts; {len(errors)} errors")
    for e in errors[:10]:
        print("  ", e)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://127.0.0.1:8000")
    ap.add_argument("--users", type=int, default=500)
    ap.add_argument("--groups", type=int, default=30)
    ap.add_argument("--posts", type=int, default=100)
    ap.add_argument("--prefix", default="ld_")
    ap.add_argument("--out", default="/tmp/agora-load-users.json")
    ap.add_argument("--conc", type=int, default=8, help="parallel profile writes (use 1 on SQLite: it locks)")
    a = ap.parse_args()
    ids = make_users(a.users, a.prefix)
    asyncio.run(fill(a.api, ids, a.groups, a.posts, a.conc))
    Path(a.out).write_text(json.dumps(ids))


if __name__ == "__main__":
    main()

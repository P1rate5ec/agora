"""Seed for ground.live.mjs: people, groups and connections only (every feature is driven through the screens).

Run with the API's own environment (AGORA_DATABASE_URL, PYTHONPATH=services). `seed <run>` prints the ids as JSON;
`overdue <table> <id>` moves one row's time limit into the past, so that a time limit can be walked without waiting."""
from __future__ import annotations

import json
import sys
from datetime import timedelta

from sqlalchemy import text

import agora.main as main
from agora.core.db import session_factory
from agora.core.groups import add_member, create_group
from agora.core.ids import utcnow
from agora.core.models import User

TABLES = {"referee_sessions", "score_proposals", "travelinganalysis_packages"}


def seed(run: str) -> dict:
    from agora.modules.requests.models import Connection

    db = session_factory()()
    names = {"ada": "Ada Rain", "alan": "Alan Rain", "ana": "Ana Rain", "bea": "Bea Station", "ben": "Ben Station",
             "cy": "Cy Outside", "dee": "Dee Private"}
    ids = {}
    for key, name in names.items():
        u = User(id=f"w{run}{key}", display_name=name, email=f"{key}.{run}@example.org", adult_confirmed=True,
                 age_checked=True)
        db.add(u)
        ids[key] = u.id
    db.flush()

    def group(name: str, admin: str, others: dict[str, str], public: bool) -> str:
        g = create_group(db, name, ids[admin], [], kind="study")
        g.meta = {**(g.meta or {}), "visibility": "public" if public else "private", "discoverable": public}
        for who, role in others.items():
            add_member(db, g.id, ids[who], role)
        return g.id

    groups = {"rain": group(f"Rain Models {run}", "ada", {"alan": "admin", "ana": "member"}, True),
              "station": group(f"Station Keepers {run}", "bea", {"ben": "member"}, True),
              "vault": group(f"Quiet Vault {run}", "dee", {}, False)}
    for a, b in (("ada", "bea"), ("ada", "cy"), ("bea", "cy")):
        lo, hi = sorted((ids[a], ids[b]))
        db.add(Connection(user_a=lo, user_b=hi))
    db.commit()
    return {"users": ids, "groups": groups}


def overdue(table: str, row: str) -> dict:
    if table not in TABLES:
        raise SystemExit("unknown table")
    db = session_factory()()
    n = db.execute(text(f"UPDATE {table} SET expires_at = :t WHERE id = :i"),  # noqa: S608 - fixed list above
                   {"t": utcnow() - timedelta(minutes=1), "i": row}).rowcount
    db.commit()
    return {"changed": n}


if __name__ == "__main__":
    main.load_modules()
    out = seed(sys.argv[2]) if sys.argv[1] == "seed" else overdue(sys.argv[2], sys.argv[3])
    print(json.dumps(out))

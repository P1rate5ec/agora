#!/usr/bin/env python3
"""Seed and time-travel helper for web/e2e/discovery.live.mjs. Throwaway LOCAL databases only.

    discovery_seed.py seed <tag> [--reset] members, three groups, connections, imported works; prints JSON
    discovery_seed.py job <name> [days]   run one worker job now (e.g. raceradar.run_daily), or as if `days` later
    discovery_seed.py age <table> <days>  move a table's timestamps into the past, so "later" flows can run

Reads AGORA_DATABASE_URL like the services do. All people and papers are made up.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "services"))

PEOPLE = {  # key: (name, field, topics, methods)
    "ada": ("Ada Walk", "Ecology", ["soil fungi", "carbon flux"], ["isotope labelling", "field sampling"]),
    "bea": ("Bea Walk", "Ecology", ["soil fungi", "mycorrhiza"], ["confocal microscopy", "sequencing"]),
    "cy": ("Cy Walk", "Computer science", ["image analysis", "soil fungi"], ["segmentation", "statistics"]),
    "dee": ("Dee Walk", "Physics", ["spectroscopy", "soil fungi"], ["mass spectrometry", "isotope labelling"]),
    "eve": ("Eve Walk", "Ecology", ["carbon flux", "soil fungi"], ["isotope labelling", "modelling"]),
    "fay": ("Fay Walk", "Chemistry", ["soil chemistry", "carbon flux"], ["chromatography"]),
}
GROUPS = {"alpha": ("Root Lab", ["ada", "bea", "eve"]), "beta": ("Image Lab", ["cy", "dee", "fay"]),
          "gamma": ("Soil Lab", ["eve"])}  # the third team the Near-Miss Exchange waits for
LAB_ALUMNI = ("dee", "eve", "fay")  # each once wrote a paper with the same made-up lab head (Two-Way References)
# Members who chose to show their research to everyone. By default topics and methods are for matches only.
OPEN_PROFILE = {f: "public" for f in ("bio", "fields", "methods", "topics")}
SHOWS_ALL = ("cy", "eve")
CONNECTED = [("ada", "bea"), ("ada", "cy"), ("bea", "cy"), ("ada", "eve")]
AGEABLE = ("users", "raceradar_fingerprints", "nearmiss_reports", "labrefs_invites", "labrefs_threads",
           "vault_recovery_requests", "anomaly_entries", "outsideear_requests", "outsideear_offers",
           "outsideear_conversations", "outsideear_messages")


def orcid_id(n: int) -> str:
    """A made-up iD with a correct check digit."""
    digits = f"{n:015d}"
    total = 0
    for ch in digits:
        total = (total + int(ch)) * 2
    check = (12 - total % 11) % 11
    s = digits + ("X" if check == 10 else str(check))
    return "-".join(s[i:i + 4] for i in range(0, 16, 4))


def reset(db) -> None:
    """Empty every table. Only a database whose name says it is for the walk."""
    from agora.core.db import Base

    name = urlsplit(os.environ["AGORA_DATABASE_URL"]).path
    if not any(word in name for word in ("walk", "discovery")):
        raise SystemExit("--reset: the database name must contain 'walk' or 'discovery'")
    for table in reversed(Base.metadata.sorted_tables):
        db.execute(table.delete())


def seed(db, tag: str) -> dict:
    from agora.core.groups import create_group
    from agora.core.ids import utcnow
    from agora.core.models import User
    from agora.modules.account.models import AccountTermsAcceptance
    from agora.modules.account.terms import CURRENT
    from agora.modules.integrations.models import IntegrationWork
    from agora.modules.matching import api as matching
    from agora.modules.profile.models import Profile
    from agora.modules.requests.models import Connection

    now = utcnow()
    ids = {k: f"walk{tag}-{k}" for k in PEOPLE}
    pi = orcid_id(990000)
    orcids = {k: orcid_id(1000 + i) for i, k in enumerate(PEOPLE)}
    for key, (name, field, topics, methods) in PEOPLE.items():
        db.add(User(id=ids[key], display_name=name, age_checked=True, adult_confirmed=True, orcid=orcids[key],
                    created_at=now - timedelta(days=40)))
        db.add(AccountTermsAcceptance(user_id=ids[key], version=CURRENT, accepted_at=now))
        db.add(Profile(user_id=ids[key], display_name=name, bio=f"{field}: {', '.join(topics)}.", fields=[field],
                       topics=topics, methods=methods, career_stage="phd", languages=["en"],
                       open_questions=[f"How does {topics[0]} change with drought?"],
                       visibility=OPEN_PROFILE if key in SHOWS_ALL else {},
                       onboarding={"finished_at": now.isoformat()}))
        db.add(IntegrationWork(user_id=ids[key], source="orcid", external_id=f"{tag}-{key}-1",
                               doi=f"10.5555/walk.{tag}.{key}", year=2025, unverified=False,
                               title=f"{topics[0].capitalize()} measured with {methods[0]}",
                               abstract=f"We study {', '.join(topics)} using {' and '.join(methods)}.",
                               topics=[{"name": t, "field": field} for t in topics],
                               coauthor_keys=[orcids[key], pi] if key in LAB_ALUMNI else [orcids[key]]))
    db.flush()
    for a, b in CONNECTED:
        x, y = sorted((ids[a], ids[b]))
        db.add(Connection(user_a=x, user_b=y))
    groups = {}
    for key, (name, members) in GROUPS.items():
        g = create_group(db, f"{name} {tag}", ids[members[0]], [ids[m] for m in members[1:]],
                         description=f"A made-up lab for the walk ({name}).")
        groups[key] = {"id": g.id, "name": g.name}
    db.flush()
    for key in PEOPLE:
        matching.refresh_fingerprint(db, ids[key])
    return {"tag": tag, "ids": ids, "names": {k: v[0] for k, v in PEOPLE.items()}, "groups": groups,
            "pi_orcid": pi, "orcids": orcids}


def run_job(name: str, days_later: float = 0) -> dict:
    from agora.core.db import session_factory
    from agora.core.ids import utcnow
    from agora.jobs import all_jobs

    job = next((j for j in all_jobs() if j.name == name), None)
    if job is None or job.func is None:
        raise SystemExit(f"no job named {name}")
    db = session_factory()()
    try:
        result = job.run(db, utcnow() + timedelta(days=days_later))
        db.commit()
        return {"job": name, "result": str(result)}
    finally:
        db.close()


def age(db, table: str, days: float) -> dict:
    from agora.core.db import Base
    from sqlalchemy import DateTime, update

    if table not in AGEABLE:
        raise SystemExit(f"age: one of {AGEABLE}")
    t = Base.metadata.tables[table]
    moved = {c.name: c - timedelta(days=days) for c in t.columns if isinstance(c.type, DateTime)}
    return {"table": table, "rows": db.execute(update(t).values(moved)).rowcount}


def main() -> None:
    url = os.environ.get("AGORA_DATABASE_URL", "")
    host = urlsplit(url.replace("+psycopg", "")).hostname
    if not url or (not url.startswith("sqlite") and host not in ("localhost", "127.0.0.1")):
        raise SystemExit("AGORA_DATABASE_URL must name a throwaway database on this machine")
    from agora.main import create_app

    create_app()  # registers every module's tables and event handlers
    from agora.core.db import session_factory

    cmd, *args = sys.argv[1:] or ["?"]
    if cmd == "job":
        print(json.dumps(run_job(args[0], float(args[1]) if len(args) > 1 else 0)))
        return
    db = session_factory()()
    try:
        if cmd == "seed":
            if "--reset" in args:
                reset(db)
            out = seed(db, args[0])
        elif cmd == "age":
            out = age(db, args[0], float(args[1]))
        else:
            raise SystemExit(__doc__)
        db.commit()
        print(json.dumps(out))
    finally:
        db.close()


if __name__ == "__main__":
    main()

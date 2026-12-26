"""Database helper of trust.live.mjs (local throwaway database only): members, a group, ties, and dates moved into the
past. Everything the features themselves do is driven through the screens, never here.

  python trust.live.py seed RUN             -> JSON {name: {id, name}, group}
  python trust.live.py age TABLE ID COL...  -> moves these dates of one row to one minute ago
  python trust.live.py job NAME             -> runs one periodic job, commits, prints what it did
  python trust.live.py funded STUDY_ID      -> what the card partner's webhook does once the team paid
  python trust.live.py connect A B          -> an accepted connection between two members
  python trust.live.py get TABLE ID COL     -> one value
"""
from __future__ import annotations

import json
import sys
from datetime import timedelta

from sqlalchemy import text

from agora.core.config import get_settings
from agora.core.db import init_db, session_factory
from agora.core.ids import utcnow

TABLES = ("blindvalidation_studies", "outsidetesters_findings", "outsidetesters_sessions", "outsidetesters_enrollments")
COLUMNS = ("result_deadline", "publish_at", "open_by", "invited_at", "triage_due_at", "dispute_due_at", "disclose_at",
           "expires_at", "agreed_rules_at", "state", "payment_state", "deal_id")
PEOPLE = {"team": ("Tova Lind", ["Biochemistry"], ["Enzyme assays"]), "lab": ("Lars Moe", ["Biochemistry"], ["Calorimetry"]),
          "lab2": ("Lia Sand", ["Biochemistry"], ["Mass spectrometry"]), "friend": ("Finn Berg", ["Biochemistry"], ["Imaging"]),
          "owner": ("Olga Rask", ["Hydrology"], ["Modelling"]), "arbiter": ("Arne Holt", ["Statistics"], ["Peer review"]),
          "arbiter2": ("Asta Vik", ["Statistics"], ["Meta analysis"]), "tester": ("Tess Dahl", ["Hydrology"], ["Field work"]),
          "tester2": ("Tom Ness", ["Hydrology"], ["Gauging"]), "outsider": ("Oda Fjell", ["History"], ["Archives"])}


def seed(db, run: str) -> dict:
    from agora.core.groups import create_group
    from agora.core.models import User
    from agora.modules.integrations.models import IntegrationConnection, IntegrationWork
    from agora.modules.matching import api as matching
    from agora.modules.profile.models import Profile

    out: dict = {}
    for key, (name, fields, methods) in PEOPLE.items():
        full = f"{name} {run}"
        u = User(display_name=full, email=f"{key}.{run}@example.org", adult_confirmed=True, age_checked=True,
                 zulip_user_id=f"z{key}{run}", mastodon_account_id=f"m{key}{run}")
        db.add(u)
        db.flush()
        vis = {f: "public" for f in ("display_name", "bio", "fields", "methods", "topics")}
        db.add(Profile(user_id=u.id, display_name=full, bio=f"{name} works in {fields[0]}.", fields=fields,
                       methods=methods, topics=fields, career_stage="faculty", visibility=vis))
        db.flush()
        if key.startswith("tester"):
            db.add(IntegrationConnection(user_id=u.id, source="orcid", account_id=f"0000-{key}-{run}", consent_at=utcnow(),
                                         unverified=False))
            db.add(IntegrationWork(user_id=u.id, source="orcid", external_id=f"{key}{run}", doi=f"10.5555/{key}.{run}",
                                   title=f"Rain gauges by {name}", topics=[{"name": "Rain", "field": "Hydrology"}],
                                   coauthor_keys=[], unverified=False))
        db.flush()
        matching.refresh_fingerprint(db, u.id)
        out[key] = {"id": u.id, "name": full}
    out["group"] = {"id": create_group(db, f"Rain Lab {run}", out["owner"]["id"]).id, "name": f"Rain Lab {run}"}
    connect(db, out["team"]["id"], out["friend"]["id"])
    return out


def connect(db, a: str, b: str) -> dict:
    from agora.modules.requests.models import Connection

    db.add(Connection(user_a=min(a, b), user_b=max(a, b)))
    return {"ok": True}


def age(db, table: str, row: str, *cols: str) -> dict:
    assert table in TABLES and set(cols) <= set(COLUMNS)
    for c in cols:
        db.execute(text(f"UPDATE {table} SET {c} = :t WHERE id = :i"), {"t": utcnow() - timedelta(minutes=1), "i": row})
    return {"ok": True}


def get(db, table: str, row: str, col: str) -> dict:
    assert table in TABLES and col in COLUMNS
    return {"value": str(db.execute(text(f"SELECT {col} FROM {table} WHERE id = :i"), {"i": row}).scalar_one())}


def job(db, name: str) -> dict:
    from agora.modules.blindvalidation import api as bv
    from agora.modules.outsidetesters import api as ot

    return {"blindvalidation": bv, "outsidetesters": ot}[name].advance_due(db)


def funded(db, study: str) -> dict:
    from agora.modules.escrow import api as escrow

    return {"state": escrow.mark_funded(db, get(db, "blindvalidation_studies", study, "deal_id")["value"])["state"]}


def main() -> None:
    s = get_settings()
    if s.is_production or not any(h in s.database_url for h in ("@127.0.0.1", "@localhost")):
        raise SystemExit("only for a local throwaway database")
    from agora.main import load_modules

    load_modules()
    init_db()
    db = session_factory()()
    cmd, *args = sys.argv[1:]
    out = {"seed": seed, "age": age, "job": job, "funded": funded, "connect": connect, "get": get}[cmd](db, *args)
    db.commit()
    print(json.dumps(out))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Databases of scripts/feature_alone.sh (web/e2e/alone.live.mjs): throwaway LOCAL Postgres only.

    alone_db.py clone <server url> <template> <name>   a fresh copy of a template database (seconds)
    alone_db.py create <server url> <name>             an empty database with pgvector
    alone_db.py drop <server url> <name>
    alone_db.py people                                 members of AGORA_DATABASE_URL, made ready to sign in; prints JSON
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "services"))


def local(url: str) -> str:
    if urlsplit(url.replace("+psycopg", "")).hostname not in ("localhost", "127.0.0.1"):
        raise SystemExit("only for a throwaway Postgres on this machine")
    return url.replace("postgresql+psycopg:", "postgresql:")


def safe(name: str) -> str:
    if not re.fullmatch(r"walk[a-z0-9_]*", name):
        raise SystemExit("database names must start with 'walk'")
    return name


def admin(server: str, *statements: str) -> None:
    import psycopg

    with psycopg.connect(f"{local(server)}/postgres", autocommit=True) as c:
        for s in statements:
            c.execute(s)


def create(server: str, name: str) -> None:
    import psycopg

    admin(server, f'DROP DATABASE IF EXISTS "{safe(name)}" WITH (FORCE)', f'CREATE DATABASE "{name}"')
    with psycopg.connect(f"{local(server)}/{name}", autocommit=True) as c:
        c.execute("CREATE EXTENSION IF NOT EXISTS vector")


def people() -> list[dict]:
    """Everybody a walk made, oldest first, with what the app asks for once (Terms, onboarding) out of the way."""
    from sqlalchemy import select

    from agora.core.db import session_factory
    from agora.core.ids import utcnow
    from agora.core.models import GroupMember, User
    from agora.main import load_modules

    local(os.environ["AGORA_DATABASE_URL"])
    load_modules()
    from agora.modules.account.models import AccountTermsAcceptance
    from agora.modules.account.terms import CURRENT
    from agora.modules.profile.models import Profile

    out = []
    with session_factory()() as db:
        for u in db.scalars(select(User).where(User.is_agent.is_(False)).order_by(User.created_at, User.id)):
            if (u.status or "active") != "active" or not u.age_checked:
                continue
            p = db.scalar(select(Profile).where(Profile.user_id == u.id))
            if p is None:
                p = Profile(user_id=u.id, display_name=u.display_name)
                db.add(p)
            if not (p.onboarding or {}).get("finished_at"):
                p.onboarding = {**(p.onboarding or {}), "finished_at": utcnow().isoformat()}
            if not db.scalar(select(AccountTermsAcceptance).where(AccountTermsAcceptance.user_id == u.id)):
                db.add(AccountTermsAcceptance(user_id=u.id, version=CURRENT, accepted_at=utcnow()))
            groups = list(db.scalars(select(GroupMember.group_id).where(GroupMember.user_id == u.id)))
            out.append({"id": u.id, "name": u.display_name, "groups": groups})
        db.commit()
    return out


def main(argv: list[str]) -> None:
    match argv:
        case ["create", server, name]:
            create(server, name)
        case ["clone", server, template, name]:
            admin(server, f'DROP DATABASE IF EXISTS "{safe(name)}" WITH (FORCE)',
                  f'CREATE DATABASE "{name}" TEMPLATE "{safe(template)}"')
        case ["drop", server, name]:
            admin(server, f'DROP DATABASE IF EXISTS "{safe(name)}" WITH (FORCE)')
        case ["people"]:
            print(json.dumps(people()))
        case _:
            raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])

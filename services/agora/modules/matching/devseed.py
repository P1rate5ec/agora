"""TEST-ONLY seeding of a synthetic research community, to walk the network ranker on a test deployment.

    python -m agora.modules.matching.devseed --accounts e2e-1-ada,e2e-1-bea,... [--dry-run | --remove] [--state PATH]

Refuses to run unless AGORA_ALLOW_DEV_SEED=1 AND the deployment is not production, or is marked a test deployment
(AGORA_TEST_DEPLOYMENT=1, written by infra/deploy/test-server/setup.sh). Only accounts whose e-mail name starts with a
test prefix (e2e-, weblive-, tester, persona-) are touched; humans, active, no admin, no ORCID iD, no imported works.
Written through the modules' own functions (profile.service.apply, integrations.service connect + sync with an
in-process fake OpenAlex client, matching.api.refresh_fingerprint), so the real code paths run. Not a route: this
module has no `router` and nothing imports it. `--remove` restores what the snapshot recorded and clears what the
seeded state produced (the syncs it counted, Collisions of seeded accounts made since, and their notifications).
Snapshots live in the database (`matching_devseed_state`), so a recreated container can still undo the seed; `--state`
only imports a snapshot file written by an older version.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from agora.core.config import get_settings
from agora.core.ids import utcnow
from agora.core.models import User

from . import api as matching_api
from . import devseed_data as data
from .models import Collision, DevSeedState, Fingerprint

TEST_PREFIXES = ("e2e-", "weblive-", "tester", "persona-")
SOURCE = "openalex"
PROFILE_FIELDS = ("bio", "fields", "methods", "topics", "career_stage", "goals", "languages", "timezone",
                  "open_questions", "availability", "links", "visibility", "agent_shareable", "onboarding")


class SeedRefused(Exception):
    pass


def check_enabled(environ: dict[str, str] | None = None) -> None:
    env = os.environ if environ is None else environ
    if env.get("AGORA_ALLOW_DEV_SEED") != "1":
        raise SeedRefused("refused: set AGORA_ALLOW_DEV_SEED=1 for this one command (test deployments only)")
    if get_settings().is_production and env.get("AGORA_TEST_DEPLOYMENT") != "1":
        raise SeedRefused("refused: this is a production deployment and AGORA_TEST_DEPLOYMENT=1 is not set "
                          "(infra/deploy/test-server/setup.sh sets it on the private test server)")


def _local_part(user: User) -> str:
    return (user.email or "").split("@", 1)[0].lower()


def resolve(db: Session, ident: str) -> User:
    """A user by id, or by account name (the e-mail name, which the test server makes equal to the username)."""
    ident = ident.strip()
    user = db.get(User, ident)
    if user is None:
        like = ident.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "@%"
        found = list(db.execute(select(User).where(User.email.ilike(like, escape="\\"))).scalars())
        if len(found) != 1:
            raise SeedRefused(f"refused: {ident!r} matches {len(found)} accounts (need exactly one)")
        user = found[0]
    if not _local_part(user).startswith(TEST_PREFIXES):
        raise SeedRefused(f"refused: {ident!r} is not marked as a test account (name must start with "
                          f"{', '.join(TEST_PREFIXES)})")
    if user.is_agent or user.is_admin or user.status != "active":
        raise SeedRefused(f"refused: {ident!r} is an agent, an admin or not active")
    return user


def _is_ours(user: User) -> bool:
    return bool(user.orcid) and user.orcid.startswith(data.ORCID_PREFIX)


def _refuse_if_real_data(db: Session, user: User) -> None:
    from agora.modules.integrations import clients_more
    from agora.modules.integrations import service as integ

    if user.orcid and not _is_ours(user):
        raise SeedRefused(f"refused: {_local_part(user)} has an ORCID iD of its own")
    if not _is_ours(user) and (integ.list_works(db, user.id)
                               or any(integ.get_connection(db, user.id, s) for s in clients_more.SOURCES)):
        raise SeedRefused(f"refused: {_local_part(user)} already has imported works or connections")


def plan(accounts: list[str], users: list[User]) -> list[dict]:
    members = data.build(len(users))
    return [{"role": m.role, "account": _local_part(u), "user_id": u.id, "orcid": m.orcid, "works": len(m.works),
             "coauthor_keys": sorted({k for w in m.works for k in w["coauthor_keys"]}),
             "topics": m.profile["topics"], "fields": m.profile["fields"]} for m, u in zip(members, users, strict=True)]


def _rows(db: Session) -> dict[str, DevSeedState]:
    return {r.user_id: r for r in db.execute(select(DevSeedState)).scalars()}


def _import_legacy(db: Session, path: Path | None) -> None:
    """A snapshot file from an older version (temp dir): its accounts join the database state, first snapshot wins."""
    if path is None or not path.exists():
        return
    have = _rows(db)
    for uid, snap in json.loads(path.read_text()).items():
        if uid not in have:
            db.add(DevSeedState(user_id=uid, snapshot=snap, syncs={}))
    db.flush()


def _snapshot(db: Session, user: User) -> dict:
    from agora.modules.profile import service as profile

    row = profile.get_row(db, user.id)
    return {"had_profile": row is not None, "had_fingerprint": db.execute(
        select(Fingerprint.id).where(Fingerprint.user_id == user.id)).first() is not None,
        "profile": {f: getattr(row, f) for f in PROFILE_FIELDS} if row is not None else None,
        "display_name": row.display_name if row is not None else None}


def apply(db: Session, accounts: list[str], state_path: Path | None = None, dry_run: bool = False) -> list[dict]:
    """Create or update the community for these accounts (in the order given: the first is the viewer)."""
    from agora.modules.integrations import clients_more
    from agora.modules.integrations import service as integ
    from agora.modules.profile import service as profile
    from agora.modules.profile.schemas import ProfileIn

    check_enabled()
    if len(set(accounts)) != len(accounts):
        raise SeedRefused("refused: an account is listed twice")
    users = [resolve(db, a) for a in accounts]
    if len({u.id for u in users}) != len(users):
        raise SeedRefused("refused: two names are the same account")
    for u in users:
        _refuse_if_real_data(db, u)
    out = plan(accounts, users)
    if dry_run:
        return out
    _import_legacy(db, state_path)
    state = _rows(db)
    members = data.build(len(users))
    fake = clients_more.FakeClient(works={m.orcid: m.works for m in members})
    clients_more.set_client(SOURCE, fake)
    try:
        for m, u in zip(members, users, strict=True):
            row = state.get(u.id)
            if row is None:  # the first run's snapshot is the one to go back to
                row = state[u.id] = DevSeedState(user_id=u.id, snapshot=_snapshot(db, u), syncs={})
                db.add(row)
            u.orcid = m.orcid
            db.flush()
            profile.apply(db, u.id, ProfileIn(**m.profile))
            integ.connect(db, u.id, SOURCE, True, m.orcid)  # account == signed-in iD: verified works
            integ.sync(db, u.id, SOURCE)
            day = utcnow().date().isoformat()
            row.syncs = {**(row.syncs or {}), day: int((row.syncs or {}).get(day, 0)) + 1}  # given back by remove
        db.flush()
        for u in users:
            matching_api.refresh_fingerprint(db, u.id)
    finally:
        clients_more.reset_clients()
    return out


def remove(db: Session, accounts: list[str] | None = None, state_path: Path | None = None) -> list[str]:
    """Undo `apply` for these accounts (default: every seeded account in the database state)."""
    from agora.modules.integrations import api as integ_api
    from agora.modules.integrations import service as integ
    from agora.modules.profile import service as profile

    check_enabled()
    _import_legacy(db, state_path)
    state = _rows(db)
    ids = [resolve(db, a).id for a in accounts] if accounts else list(state)
    done = []
    for uid in ids:
        user = db.get(User, uid)
        row = state.get(uid)
        if user is None and row is not None:  # the account is gone: nothing left to restore
            db.delete(row)
            continue
        if user is None or not _is_ours(user):
            continue
        conn = integ.get_connection(db, uid, SOURCE)
        if conn is not None and conn.account_id == user.orcid:
            integ.disconnect(db, uid, SOURCE)
        user.orcid = None
        snap = row.snapshot if row is not None else None
        if snap is not None and snap["had_profile"]:
            prow = profile.ensure_row(db, uid)
            for f in PROFILE_FIELDS:
                setattr(prow, f, snap["profile"][f])
            prow.display_name = snap["display_name"] or ""
        elif snap is not None:
            profile.erase(db, uid)
        db.flush()
        matching_api.refresh_fingerprint(db, uid)
        if snap is not None and not snap["had_fingerprint"]:
            fp = db.execute(select(Fingerprint).where(Fingerprint.user_id == uid)).scalar_one_or_none()
            if fp is not None:
                db.delete(fp)
        if row is not None:
            for day, n in (row.syncs or {}).items():
                integ_api.return_syncs(db, uid, day, int(n))
            _drop_collisions(db, uid, row.created_at)
            db.delete(row)
        done.append(uid)
    db.flush()
    return done


def _drop_collisions(db: Session, user_id: str, since: datetime) -> None:
    """Collisions of a seeded account made since it was seeded (they came from the synthetic community), and the
    notifications that announced them to both sides."""
    from agora.modules.notifications import api as notifications

    rows = db.execute(select(Collision).where(or_(Collision.user_a == user_id, Collision.user_b == user_id))).scalars()
    for c in list(rows):
        at = c.created_at if c.created_at.tzinfo else c.created_at.replace(tzinfo=UTC)
        if at < (since if since.tzinfo else since.replace(tzinfo=UTC)):
            continue
        for me, other in ((c.user_a, c.user_b), (c.user_b, c.user_a)):
            notifications.delete_items(db, me, "matching.collision", {"user_id": other, "week": c.week})
        db.delete(c)
    db.flush()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--accounts", help="comma-separated account names or ids; the first is the viewer (5 to 12)")
    ap.add_argument("--dry-run", action="store_true", help="print what would be written; write nothing")
    ap.add_argument("--remove", action="store_true", help="remove what a previous run created")
    ap.add_argument("--state", type=Path, default=None,
                    help="import a snapshot file written by an older version (state now lives in the database)")
    args = ap.parse_args(argv)
    accounts = [a for a in (args.accounts or "").replace(" ", ",").split(",") if a]
    if not args.remove and not accounts:
        ap.error("--accounts is required")
    from agora.core.db import session_factory
    from agora.main import load_modules

    load_modules()  # event handlers of every module (profile.updated, integrations.synced, ...)
    db = session_factory()()
    try:
        if args.remove:
            done = remove(db, accounts or None, args.state)
            db.commit()
            print(f"removed seeded data for {len(done)} accounts")
            return 0
        out = apply(db, accounts, args.state, dry_run=args.dry_run)
        for row in out:
            print(f"{'would write' if args.dry_run else 'wrote'}: {json.dumps(row)}")
        if args.dry_run:
            db.rollback()
        else:
            db.commit()
        print("ROLES " + json.dumps([{k: r[k] for k in ("role", "account", "user_id")} for r in out]))
        return 0
    except SeedRefused as exc:
        db.rollback()
        print(str(exc), file=sys.stderr)
        return 2
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())

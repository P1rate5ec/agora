"""Every route with an object in its address, called for a real object of somebody else.

Every table holds one row of one member, with a marker in every text (seed.py). An unrelated member, a member the owner
blocked, a stranger's AI agent and a visitor without a sign-in then try every route on it. Nobody may read a marker or change
a row, except where the object is made to be seen or acted on by others (READABLE, WRITABLE, each with the reason)."""
from __future__ import annotations

import os
import re

import pytest

from agora.core.groups import create_group
from tests.authz.bodies import body_maker
from tests.authz.gates import STAFF, gate
from tests.authz.objects_allowed import READABLE, WRITABLE
from tests.authz.routes import all_routes
from tests.authz.seed import MARK, module_of, seed, stems, tables
from tests.authz.test_gates import app_client  # noqa: F401 - the shared app fixture
from tests.conftest import auth

ROUTES = [r for r in all_routes() if "{" in r.path and not r.deps & STAFF and gate(r) != "agent_token"]
pytestmark = pytest.mark.skipif(bool(os.environ.get("AGORA_TEST_DATABASE_URL")), reason="puts the SQLite file back after each try")
MODULES = sorted({r.module for r in ROUTES})
MAX_TRIES = 6  # objects tried for one route when its parameter names do not say which kind it wants
# Rows any caller may add or change as a side effect of any request, about themselves.
OWN_TRACES = re.compile(r"moderation_rate_events|event_log|event_outbox|core_side_effects|staffaudit_|agents_budget|tripwire_")


def _digest(con) -> dict[str, set[str]]:
    out = {}
    for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
        if not OWN_TRACES.search(t):
            out[t] = {repr(r) for r in con.execute(f'SELECT * FROM "{t}"').fetchall()}
    return out


def _paths(r, world, classes) -> list[str]:
    """The route's address with real ids: the table a parameter is named after, else each table of the module."""
    mine = {t: c for t, c in classes.items() if module_of(c) == r.module and t in world.ids}
    known: dict[str, str] = {}
    unknown = []
    for name in re.findall(r"\{(\w+)", r.path):
        stem = name.removesuffix("_id")
        if stem in ("group", "gid"):
            known[name] = world.group
        elif stem in ("user", "member", "owner", "uid", "reviewer", "contact"):
            known[name] = world.owner
        else:
            before = r.path.split("{" + name)[0].rstrip("/").split("/")[-1].replace("-", "_")
            singular = re.sub(r"ies$", "y", before) if before.endswith("ies") else before.rstrip("s")
            hit = next((t for s in (stem, singular) for t, c in mine.items() if s in stems(t, c)), None)
            if hit:
                known[name] = world.ids[hit]
            else:
                unknown.append(name)
    options = [world.ids[t] for t in list(mine)[:MAX_TRIES]] if unknown else [""]
    return list(dict.fromkeys(re.sub(r"\{(\w+)[^}]*\}", lambda m, o=o: known.get(m.group(1), o), r.path) for o in options))


def test_nearly_every_table_gets_a_row(db, make_user):
    owner = make_user("Owner")
    g = create_group(db, "Lab", owner.id)
    world = seed(db, owner.id, g.id)
    assert len(world.failed) <= 5, world.failed
    assert len(world.ids) > 300


@pytest.mark.parametrize("module", MODULES)
def test_nobody_else_reads_or_changes_it(app_client, db, make_user, module):  # noqa: F811
    from agora.core import db as core_db
    from agora.modules.moderation.models import Block

    owner, stranger, blocked = make_user(f"{MARK} owner"), make_user("Stranger"), make_user("Blocked")
    agent = make_user("Agent", is_agent=True, owner_user_id=stranger.id)
    g = create_group(db, f"{MARK} lab", owner.id)
    world = seed(db, owner.id, g.id)
    db.add(Block(blocker_id=owner.id, blocked_id=blocked.id))
    db.commit()
    con = core_db.get_engine().raw_connection().driver_connection
    start, before = con.serialize(), _digest(con)
    people = {"visitor": {}, "stranger": auth(stranger), "blocked": auth(blocked), "agent": auth(agent)}
    classes, wrong, make_body = tables(), [], body_maker(app_client.app)
    for r in (x for x in ROUTES if x.module == module):
        body = make_body(r.method, r.path, world) or {}
        for path in _paths(r, world, classes):
            for who, headers in people.items():
                kw = {"json": body} if r.method in ("POST", "PUT", "PATCH") else {}
                writes = con.total_changes
                got = app_client.request(r.method, path, headers=headers, follow_redirects=False, **kw)
                if got.status_code >= 500 and got.status_code != 503:
                    wrong.append(f"{r.key} as {who}: server error {got.status_code}")
                if MARK in got.text and not (r.key in READABLE and (who != "blocked" or READABLE[r.key][0] == "all")):
                    wrong.append(f"{r.key} as {who} ({got.status_code}) shows {re.findall(MARK + r'[ .a-z_]*', got.text)[:3]}")
                if r.method != "GET" and got.status_code < 300 and r.key not in WRITABLE:
                    wrong.append(f"{r.key} as {who} ({got.status_code}) worked: {got.text[:120]}")
                if con.in_transaction:
                    con.rollback()
                if con.total_changes == writes:
                    continue
                after = _digest(con)
                gone = sorted(t for t in before if before[t] - after.get(t, set()))
                if gone and r.key not in WRITABLE:
                    wrong.append(f"{r.key} as {who} ({got.status_code}) changed {gone[:4]}")
                if after != before:
                    con.deserialize(start)
    assert wrong == [], f"{len(wrong)} problems:\n" + "\n".join(dict.fromkeys(wrong))

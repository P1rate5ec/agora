"""The upgrade from the last released schema with rows in every table, on real Postgres.

An empty database proves only that the DDL parses. Here every table of the released schema holds rows, the tables the
later migrations rewrite hold rows shaped as the released code wrote them, and every unique rule added since then
meets the doubles it forbids (nothing stopped them before). Then: up, compare with the models, down to exactly the old
schema, up again. Runs in its own database next to the suite's; needs AGORA_TEST_DATABASE_URL (docs/TESTING.md).
"""
from __future__ import annotations

import json
import os
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
import sqlalchemy as sa

from agora.core.db import Base
from tests.core.test_migrations import _alembic
from tests.pg.upgrade_rows import DOUBLES, ROWS, SHA

URL = os.environ.get("AGORA_TEST_DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not URL.startswith("postgresql"), reason="needs Postgres")
RELEASED = "b8c1e5f7a2d4"  # head of the released schema; move it up after a release and refresh upgrade_rows.py
MERGED = "c4d7e2a9b153"  # head of the main branch before the combined work: a server may stand there too
NOW = datetime(2026, 12, 1, 12, tzinfo=UTC)
FILLER = 2  # plain rows per table
# Left wider on purpose by its downgrade: shrinking it would break stored rules.
KEPT_WIDE = {"manyhands_studies.authorship_rule"}
# Tables whose released rows are dropped on purpose (their migration says why).
EMPTIED = {"securemsg_messages", "securemsg_deliveries", "signedskills_signatures", "signedskills_installs",
           "signedskills_revocations"}
ORPHANS = {"coldread_readings"}  # plain rows point at nothing here, and the upgrade removes such rows


@pytest.fixture
def url() -> Iterator[str]:
    base = sa.make_url(URL)
    target = base.set(database=f"{base.database}_upgrade")
    admin = sa.create_engine(base, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(sa.text(f'DROP DATABASE IF EXISTS "{target.database}" WITH (FORCE)'))
        c.execute(sa.text(f'CREATE DATABASE "{target.database}"'))
    yield target.render_as_string(hide_password=False)
    with admin.connect() as c:
        c.execute(sa.text(f'DROP DATABASE IF EXISTS "{target.database}" WITH (FORCE)'))
    admin.dispose()


def _run(url: str, *args: str) -> None:
    res = _alembic(url, *args)
    assert res.returncode == 0, (args, (res.stdout + res.stderr)[-3000:])


def _json_default(table: str, column: str) -> Any:
    model = Base.metadata.tables.get(table)
    default = getattr(model.c.get(column) if model is not None else None, "default", None)
    if default is None:
        return {}
    return default.arg(None) if callable(default.arg) else default.arg


def _value(col: sa.Column, key: str) -> Any:
    if col.foreign_keys:
        return f"id-{key}"
    kind = col.type
    if isinstance(kind, sa.DateTime):
        return NOW
    if isinstance(kind, sa.Date):
        return NOW.date()
    if isinstance(kind, sa.Boolean):
        return False
    if isinstance(kind, sa.Integer | sa.Numeric | sa.Float):
        return sum(key.encode()) % 1000
    if isinstance(kind, sa.JSON):
        return _json_default(col.table.name, col.name)
    if isinstance(kind, sa.LargeBinary):
        return key.encode()
    text = f"id-{key}" if col.name == "id" else f"{col.name}-{key}"
    return text[-kind.length:] if getattr(kind, "length", None) else text


def _insert(conn: sa.Connection, table: sa.Table, key: str, values: dict[str, Any]) -> None:
    row = {c.name: _value(c, key) for c in table.columns
           if not isinstance(c.type, sa.types.NullType) and (not c.nullable or c.name in values)}
    unknown = set(values) - set(table.columns.keys())
    assert not unknown, (table.name, unknown)
    conn.execute(table.insert().values({**row, **values}))


def _reflect(conn: sa.Connection) -> sa.MetaData:
    meta = sa.MetaData()
    meta.reflect(conn)
    return meta


def _uniques(meta: sa.MetaData) -> dict[str, tuple[str, tuple[str, ...], bool]]:
    """name -> (table, columns, has a WHERE)."""
    out = {}
    for t in meta.tables.values():
        for i in t.indexes:
            if i.unique:
                where = i.dialect_options["postgresql"].get("where") is not None
                out[f"{t.name}.{i.name}"] = (t.name, tuple(c.name for c in i.columns), where)
        for c in t.constraints:
            if isinstance(c, sa.UniqueConstraint):
                cols = tuple(x.name for x in c.columns)
                out[f"{t.name}.{c.name or '_'.join(cols)}"] = (t.name, cols, False)
    return out


def _new_uniques(old: sa.MetaData) -> list[tuple[str, tuple[str, ...], bool]]:
    """Unique rules of today's models on columns the released schema already had, without such a rule there."""
    before = {(t, cols) for t, cols, _ in _uniques(old).values()}
    return sorted({(t, cols, where) for t, cols, where in _uniques(Base.metadata).values()
                   if t in old.tables and (t, cols) not in before and set(cols) <= set(old.tables[t].columns.keys())})


def _seed(url: str, rows: list[tuple[str, dict[str, Any]]]) -> tuple[dict[str, int], set[str]]:
    """Row counts per table, and the tables that got (or whose rows hold) doubles."""
    engine = sa.create_engine(url)
    with engine.begin() as conn:
        meta = _reflect(conn)
        for t in meta.sorted_tables:
            if t.name == "alembic_version":
                continue
            for n in range(FILLER):
                _insert(conn, t, f"{n}", {})
        for name, values in rows:
            _insert(conn, meta.tables[name], values.get("id", "real"), values)
        rules = _new_uniques(meta)
        partial = {(t, cols) for t, cols, where in rules if where}
        assert partial <= set(DOUBLES), f"name states that break these new unique rules: {partial - set(DOUBLES)}"
        for t, cols, _ in rules:
            same = {c: _value(meta.tables[t].c[c], f"two-{t}-{'-'.join(cols)}"[:40]) for c in cols}
            for n, extra in enumerate(DOUBLES.get((t, cols), [{}, {}, {}])):
                at = {"created_at": NOW + timedelta(minutes=n)} if "created_at" in meta.tables[t].c else {}
                fks = {c.name: "id-0" for c in meta.tables[t].c if c.foreign_keys and c.name not in cols}
                same_fk = {c: "id-0" for c in cols if meta.tables[t].c[c].foreign_keys}
                _insert(conn, meta.tables[t], f"two{n}-{'-'.join(cols)}"[:50], {**at, **fks, **same, **same_fk, **extra})
        counts = _counts(conn, meta)
    engine.dispose()
    return counts, {t for t, _, _ in rules}


def _counts(conn: sa.Connection, meta: sa.MetaData) -> dict[str, int]:
    return {t: conn.scalar(sa.select(sa.func.count()).select_from(meta.tables[t])) for t in meta.tables}


def _shape(url: str) -> dict[str, Any]:
    """Columns (type, null, default), indexes and constraints as Postgres itself prints them."""
    engine = sa.create_engine(url)
    with engine.connect() as c:
        cols = c.execute(sa.text(
            "SELECT c.relname, a.attname, format_type(a.atttypid, a.atttypmod), a.attnotnull, "
            "pg_get_expr(d.adbin, d.adrelid) FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid "
            "LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum "
            "WHERE c.relnamespace = 'public'::regnamespace AND c.relkind = 'r' AND a.attnum > 0 AND NOT a.attisdropped"))
        shape: dict[str, Any] = {f"{r[0]}.{r[1]}": tuple(r[2:]) for r in cols}
        shape |= {r[0]: r[1] for r in c.execute(sa.text("SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'public'"))}
        shape |= {f"{r[0]}:{r[1]}": r[2] for r in c.execute(sa.text(
            "SELECT conrelid::regclass::text, conname, pg_get_constraintdef(oid) FROM pg_constraint "
            "WHERE connamespace = 'public'::regnamespace AND contype <> 'n'"))}
    engine.dispose()
    return shape


def _all(conn: sa.Connection, sql: str) -> list[tuple]:
    return [tuple(r) for r in conn.execute(sa.text(sql))]


def _check_meaning(conn: sa.Connection) -> None:
    """What the released code stored still says the same after the upgrade."""
    one = lambda sql: _all(conn, sql)[0]
    assert one("SELECT display_name, status FROM users WHERE id = 'ada'") == ("Ada", "active")
    assert one("SELECT text, embed_sig FROM feed_posts WHERE id = 'post'") == ("First result", None)
    assert one("SELECT ciphertext, sha256 FROM vault_entries WHERE id = 'entry'") == ("AAAA", SHA)
    assert one("SELECT state, total_minor FROM escrow_deals WHERE id = 'deal'") == ("in_progress", 5000)
    # publishing: no version text lost, numbers in order, the newest version is the one an author confirmed
    assert _all(conn, "SELECT content, number FROM publishing_versions WHERE manuscript_id = 'ms' ORDER BY number") == [
        ("first", 1), ("second", 2), ("second again", 3), ("third", 4)]
    assert one("SELECT confirmed_version_id, consent_submission_id FROM publishing_authors WHERE id = 'author'") == (
        "v3", "sub")
    assert _all(conn, "SELECT id, reviewer_id FROM publishing_invitations WHERE manuscript_id = 'ms' ORDER BY id") == [
        ("inv1", "bo"), ("inv2", "")]  # both have a review: neither is dropped
    assert one("SELECT count(*) FROM publishing_reviews WHERE manuscript_id = 'ms'") == (2,)
    assert _all(conn, "SELECT id FROM publishing_board WHERE journal_id = 'j'") == [("chief",)]
    # handovers: the one furthest on stays; filed ones stay visible to the group
    assert _all(conn, "SELECT id, status FROM handover_interviews WHERE group_id = 'lab' ORDER BY id") == [
        ("hfiled", "approved"), ("hopen", "declined"), ("hreview", "review")]
    assert one("SELECT filed_text, filed_version FROM handover_interviews WHERE id = 'hfiled'") == ("Notes", 0)
    assert _all(conn, "SELECT id FROM handover_matches WHERE project_id = 'p'") == [("magreed",)]
    assert _all(conn, "SELECT id FROM anomaly_matches WHERE entry_a = 'ea'") == [("aintro",)]
    assert _all(conn, "SELECT id FROM coldread_readings") == [("cr",)]
    assert one("SELECT author_id FROM coldread_assignments WHERE id = 'ca'") == ("ada",)
    # lists kept in JSON became rows
    assert _all(conn, "SELECT user_id FROM ifwevanish_agents WHERE deposit_id = 'dep' ORDER BY created_at") == [
        ("ada",), ("bo",)]
    assert _all(conn, "SELECT group_id, status FROM nearmiss_circle_groups WHERE circle_id = 'circle' ORDER BY group_id") == [
        ("lab", "accepted"), ("other", "invited")]
    assert _all(conn, "SELECT user_id, role FROM ipregistry_people WHERE item_id = 'title' ORDER BY 1, 2") == [
        ("ada", "creator"), ("ada", "owner"), ("bo", "contributor")]
    kept, gone = _all(conn, "SELECT test, status FROM nearmiss_reports WHERE id IN ('nplain', 'nregex') ORDER BY id")
    assert kept[0]["property"]["pattern_absent"] == ["drop table"] and kept[1] == "shared"
    assert "regex_absent" not in gone[0]["property"] and gone[1] == "withdrawn"
    # states and times filled in
    assert _all(conn, "SELECT number, status FROM coopmodel_rounds WHERE coop_id = 'coop' ORDER BY number") == [
        (1, "done"), (2, "planned")]
    assert _all(conn, "SELECT id, live_key, access FROM workspaces_workspaces WHERE group_id = 'lab' ORDER BY id") == [
        ("wnew", "lab", "public"), ("wold", None, "public")]
    assert one("SELECT currency FROM passport_spends WHERE id = 'spend'") == ("USD",)
    assert one("SELECT currency FROM passport_spends WHERE id = 'spend2'") == ("",)
    assert one("SELECT pi_orcid FROM labrefs_labs WHERE id = 'pilab'") == ("0000-0002-1825-009X",)
    assert one("SELECT source FROM missingpiece_pings WHERE id = 'ref'") == ("referral",)
    assert one("SELECT run_id FROM neutralground_exports WHERE id = 'exp'") == ("r1",)
    assert one("SELECT search_text FROM lookthenpay_listings WHERE id = 'listing'") == ("big data set",)
    assert one("SELECT activated_at IS NOT NULL FROM favorloops_loops WHERE id = 'loop'") == (True,)
    assert "actor_id" not in one("SELECT data FROM notifications_items WHERE id = 'told'")[0]
    assert one("SELECT revoked_at IS NOT NULL, state FROM securemsg_devices WHERE id = 'phone'") == (True, "revoked")
    assert _all(conn, "SELECT id FROM byoagent_oauth_grants WHERE owner_id = 'ada' AND client_id = 'c'") == [("gnew",)]
    assert one("SELECT status FROM byoagent_agents WHERE id = 'bot-old'") == ("revoked",)


def test_upgrade_with_rows_everywhere_and_back(url: str) -> None:
    _run(url, "upgrade", RELEASED)
    released = _shape(url)
    before, doubled = _seed(url, ROWS)
    _run(url, "upgrade", "head")
    _run(url, "check")
    head = _shape(url)
    engine = sa.create_engine(url)
    with engine.connect() as conn:
        meta = _reflect(conn)
        after = _counts(conn, meta)
        for t, n in before.items():
            if t in EMPTIED | ORPHANS | {"alembic_version"}:
                continue
            assert after[t] <= n and (after[t] == n or t in doubled), (t, n, after[t])
            assert after[t] >= FILLER, (t, n, after[t])
        _check_meaning(conn)
        # every unique rule of the models is really there and valid
        assert not _all(conn, "SELECT indexrelid::regclass FROM pg_index WHERE NOT indisvalid")
    engine.dispose()

    _run(url, "downgrade", RELEASED)
    back = _shape(url)
    diff = {k: (released.get(k), back.get(k)) for k in released.keys() | back.keys() if released.get(k) != back.get(k)}
    assert set(diff) <= KEPT_WIDE, json.dumps({k: str(v) for k, v in diff.items()}, indent=1)
    engine = sa.create_engine(url)
    with engine.connect() as conn:
        for sql in ("SELECT display_name FROM users WHERE id = 'ada'", "SELECT id FROM vault_entries WHERE ciphertext = 'AAAA'",
                    "SELECT title FROM escrow_deals WHERE id = 'deal'"):
            assert _all(conn, sql)
        assert _all(conn, "SELECT release_agents FROM ifwevanish_deposits WHERE id = 'dep'") == [(["ada", "bo"],)]
    engine.dispose()

    _run(url, "upgrade", "head")
    _run(url, "check")
    assert _shape(url) == head


def test_upgrade_from_the_main_branch_with_rows(url: str) -> None:
    """The same with plain rows and doubles only: the hand-written rows have the shape of the older schema."""
    _run(url, "upgrade", MERGED)
    released = _shape(url)
    before, doubled = _seed(url, [])
    _run(url, "upgrade", "head")
    _run(url, "check")
    engine = sa.create_engine(url)
    with engine.connect() as conn:
        after = _counts(conn, _reflect(conn))
    engine.dispose()
    for t, n in before.items():
        assert t in EMPTIED | ORPHANS | {"alembic_version"} or FILLER <= after[t] <= n and (after[t] == n or t in doubled), (t, n, after[t])
    _run(url, "downgrade", MERGED)
    back = _shape(url)
    diff = {k: (released.get(k), back.get(k)) for k in released.keys() | back.keys() if released.get(k) != back.get(k)}
    assert set(diff) <= KEPT_WIDE, json.dumps({k: str(v) for k, v in diff.items()}, indent=1)

"""Migration c6a1d9e4f2b7 removes copies of one match before it makes them impossible: the copy the two groups already
answered is the one that stays."""
from __future__ import annotations

import sqlite3

from tests.core.test_migrations import _alembic

AT = "2026-11-01 12:00:00.000000"


def test_the_answered_match_is_kept(tmp_path):
    path = tmp_path / "radar.db"
    url = f"sqlite+pysqlite:///{path}"
    res = _alembic(url, "upgrade", "c5a9e2d7f104")
    assert res.returncode == 0, res.stderr[-2000:]
    con = sqlite3.connect(path)
    add = ("INSERT INTO raceradar_overlaps (id, fingerprint_a, fingerprint_b, group_a, group_b, detected_at, window_ends_at, "
           "consent_a, consent_b, status, seal_ids, created_at, updated_at) VALUES (?,?,?,'ga','gb',?,?,?,?,?,'[]',?,?)")
    for oid, pair, a, b, status in (
            ("a1", "x", None, None, "pending"), ("z1", "x", 1, 1, "revealed"),
            ("a2", "y", None, None, "expired"), ("z2", "y", 1, None, "pending"),
            ("a3", "z", None, None, "pending"), ("b3", "z", None, None, "expired")):
        con.execute(add, (oid, f"fa-{pair}", f"fb-{pair}", AT, AT, a, b, status, AT, AT))
    con.commit()
    con.close()
    res = _alembic(url, "upgrade", "head")
    assert res.returncode == 0, res.stderr[-2000:]
    con = sqlite3.connect(path)
    assert {r[0] for r in con.execute("SELECT id FROM raceradar_overlaps")} == {"z1", "z2", "a3"}
    con.close()

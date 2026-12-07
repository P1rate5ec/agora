"""Third-pass N5 (a): migration c4e8a1f2b9d3 clears age flags that cannot be proven to come from the birth-date check.
Before it, an account that used the old bare /confirm-adult claim stayed adult forever (a9e13c0b7f21 copied the
claim into age_checked, and the check is write-once)."""
from __future__ import annotations

import json

import sqlalchemy as sa

from tests.core.test_migrations import _alembic

COLS = ("id, display_name, status, is_admin, is_agent, adult_confirmed, age_checked, created_at, updated_at")


def _user(conn: sa.Connection, uid: str, adult: bool, checked: bool, agent: bool = False) -> None:
    conn.execute(sa.text(f"INSERT INTO users ({COLS}) VALUES (:id, :id, 'active', 0, :ag, :a, :c, "
                         "'2026-12-01', '2026-12-01')"), {"id": uid, "a": adult, "c": checked, "ag": agent})


def test_unproven_age_flags_are_cleared(tmp_path):
    url = f"sqlite+pysqlite:///{tmp_path / 'm.db'}"
    up = _alembic(url, "upgrade", "e1f2a3b4c5d6")
    assert up.returncode == 0, up.stderr[-2000:]
    eng = sa.create_engine(url)
    with eng.begin() as conn:
        _user(conn, "bare", adult=True, checked=True)  # old bare claim, copied by a9e13c0b7f21
        _user(conn, "proven", adult=True, checked=True)  # did the birth-date check: event on record
        _user(conn, "teen", adult=False, checked=True)  # did the check as a teen: event on record
        _user(conn, "never", adult=False, checked=False)
        _user(conn, "agent", adult=True, checked=True, agent=True)
        for uid in ("proven", "teen"):
            conn.execute(sa.text("INSERT INTO event_log (id, type, payload, created_at) VALUES (:i, 'user.age_checked', "
                                 ":p, '2026-12-05')"), {"i": "e-" + uid, "p": json.dumps({"user_id": uid})})
    up = _alembic(url, "upgrade", "c4e8a1f2b9d3")
    assert up.returncode == 0, up.stderr[-2000:]
    with eng.connect() as conn:
        rows = {r.id: (bool(r.adult_confirmed), bool(r.age_checked))
                for r in conn.execute(sa.text("SELECT id, adult_confirmed, age_checked FROM users"))}
    eng.dispose()
    assert rows == {"bare": (False, False), "proven": (True, True), "teen": (False, True),
                    "never": (False, False), "agent": (True, True)}

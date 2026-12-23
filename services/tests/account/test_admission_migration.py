"""Migration d7a3f9c1e5b2 writes an admission row for every account that ever passed the sign-up check."""
from __future__ import annotations

import json
import os

import sqlalchemy as sa

from tests.core.test_migrations import _alembic

BEFORE, REV = "c4e8a2d7f9b1", "d7a3f9c1e5b2"


def test_everyone_who_ever_passed_is_admitted(tmp_path):
    url = os.environ.get("AGORA_TEST_MIGRATIONS_URL") or f"sqlite+pysqlite:///{tmp_path / 'm.db'}"
    up = _alembic(url, "upgrade", BEFORE)
    assert up.returncode == 0, up.stderr[-2000:]
    if _alembic(url, "downgrade", BEFORE).returncode != 0:  # a reused Postgres database already at head
        raise AssertionError("could not go back before the migration")
    eng = sa.create_engine(url)
    people = {  # id -> (status, agent, adult, checked, chat account)
        "adm-checked": ("active", False, True, True, None), "adm-teen": ("active", False, False, True, None),
        "adm-banned": ("banned", False, True, True, None), "adm-held": ("pending", False, False, False, None),
        "adm-reset": ("active", False, False, False, None), "adm-chat": ("active", False, False, False, "42"),
        "adm-never": ("active", False, False, False, None), "adm-gone": ("deleted", False, True, True, "43"),
        "adm-agent": ("active", True, True, True, None)}
    with eng.begin() as conn:
        for uid, (status, agent, adult, checked, chat) in people.items():
            conn.execute(sa.text(
                "INSERT INTO users (id, display_name, status, is_admin, is_agent, adult_confirmed, age_checked, zulip_user_id, "
                "created_at, updated_at) VALUES (:id, :id, :s, :f, :ag, :a, :c, :z, '2026-12-01', '2026-12-01')"),
                {"id": uid, "s": status, "f": False, "ag": agent, "a": adult, "c": checked, "z": chat})
        conn.execute(sa.text("INSERT INTO account_age_holds (id, user_id, prior_status, email_verified, created_at, updated_at) "
                             "VALUES ('adm-h', 'adm-held', 'active', :f, '2026-12-13', '2026-12-13')"), {"f": False})
        conn.execute(sa.text("INSERT INTO event_log (id, type, payload, created_at) VALUES ('adm-e', 'user.age_checked', "
                             ":p, '2026-12-05')"), {"p": json.dumps({"user_id": "adm-reset", "adult": True})})
    try:
        up = _alembic(url, "upgrade", REV)
        assert up.returncode == 0, up.stderr[-2000:]
        with eng.connect() as conn:
            rows = dict(conn.execute(sa.text("SELECT user_id, via FROM account_admissions WHERE user_id LIKE 'adm-%'")).all())
        assert rows == dict.fromkeys(("adm-checked", "adm-teen", "adm-banned", "adm-held", "adm-reset", "adm-chat"), "existing")
    finally:
        with eng.begin() as conn:
            for t, c in (("users", "id"), ("account_age_holds", "id"), ("event_log", "id"), ("account_admissions", "user_id")):
                conn.execute(sa.text(f"DELETE FROM {t} WHERE {c} LIKE 'adm-%'"))
        eng.dispose()

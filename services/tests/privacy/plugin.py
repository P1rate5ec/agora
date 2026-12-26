"""Opt-in pytest plugin: after every test of ANY module, delete each member that test made and search the database.

    AGORA_PRIVACY_SWEEP=/tmp/sweep.jsonl .venv/bin/pytest -p tests.privacy.plugin tests/<module> -q

Every module's own tests make realistic rows (JSON columns, half-finished states) that no generic seeder can invent.
What is still found after the deletion is written to the file, one JSON line per trace: {test, step errors, table, column}.
Nothing fails: this is a finder. `python -m tests.privacy.plugin /tmp/sweep.jsonl` lists what the data map does not allow.
"""
from __future__ import annotations

import json
import os
import sys
from collections import Counter
from pathlib import Path

import pytest


def _erase_all(test: str, path: str) -> None:
    from sqlalchemy import select

    from agora.core import db as core_db
    from agora.core.models import User
    from agora.modules.account import erasure

    from .sweep import traces

    s = core_db.session_factory()()
    try:
        with open(path, "a") as out:
            people = s.scalars(select(User).where(User.is_agent.is_(False), User.status != "deleted")
                               .order_by(User.created_at)).all()
            for uid, email in [(u.id, u.email) for u in people][:4]:
                er = erasure.start(s, uid)
                s.commit()
                if er is None:
                    continue
                found = [{"failed": x.step, "error": x.error} for x in erasure._steps(s, er.id) if x.status == "failed"]
                left = {(t.table, t.column, "email" if t.needle == email else "id") for t in traces(s, [uid, email or ""])}
                found += [{"table": t, "column": c, "what": w} for t, c, w in left]
                out.writelines(json.dumps({"test": test, **f}) + "\n" for f in found)
    except Exception as exc:  # noqa: BLE001 - a finder never breaks the test it follows
        s.rollback()
        with open(path, "a") as out:
            out.write(json.dumps({"test": test, "broke": f"{type(exc).__name__}: {str(exc)[:200]}"}) + "\n")
    finally:
        s.close()


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_call(item: pytest.Item):
    yield
    path = os.environ.get("AGORA_PRIVACY_SWEEP")
    if path and "db" in getattr(item, "fixturenames", ()):
        db = item.funcargs.get("db")  # type: ignore[attr-defined]
        try:
            if db is not None:
                db.commit()
        except Exception:  # noqa: BLE001
            db.rollback()
        _erase_all(item.nodeid, path)


def main(path: str) -> None:
    seen: Counter[str] = Counter()
    first: dict[str, str] = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        key = (f"FAILED STEP {r['failed']} ({r['error']})" if "failed" in r else f"BROKE {r['broke']}" if "broke" in r
               else f"{r['table']}.{r['column']} [{r['what']}]")
        seen[key] += 1
        first.setdefault(key, r["test"])
    for key, n in sorted(seen.items()):
        print(f"{n:5} {key}   {first[key]}")


if __name__ == "__main__":
    main(sys.argv[1])

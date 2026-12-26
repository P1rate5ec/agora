"""Time travel for a whole database: a pytest plugin that runs after every test of a module's own suite.

The best source of believable old data is each module's own tests: they leave groups, requests, rooms, drafts and
half-finished deals behind. After the test body this plugin moves every date in the database MONTHS back, tells the
worker that the module was off all that time, switches it on and lets the worker run as it would on the server. What
then reaches members (pushes, e-mails, chat messages, posts) is written to AGORA_TIMETRAVEL_OUT, one JSON line per test.

    AGORA_TIMETRAVEL_ALONE=after AGORA_TIMETRAVEL_OUT=/tmp/out.jsonl pytest -p tests.release.timetravel tests/missingpiece

AGORA_TIMETRAVEL_ALONE: only the launch core, the module and what it requires are on, as on a server where this one
feature was just switched on: `after` for the worker's part only (the test itself may use every feature, as before the
pause), `1` for the test as well (then many tests fail because they need another feature; useful to read, not to gate).
AGORA_TIMETRAVEL_RAW=1 leaves the pause unnoticed (what would happen without core.release_resume).
`test_backlog.py` runs it over a sample of every off module's tests; leave AGORA_TIMETRAVEL_STEP out for all of them."""
from __future__ import annotations

import gc
import json
import os
from collections import Counter
from datetime import datetime, timedelta

import pytest
from sqlalchemy import DateTime, select, update

AWAY = timedelta(days=120)
PASSES = (timedelta(0), timedelta(minutes=2), timedelta(minutes=30))


def pytest_collection_modifyitems(items: list) -> None:
    """AGORA_TIMETRAVEL_STEP=n keeps n tests of each module, spread over its files."""
    n = int(os.environ.get("AGORA_TIMETRAVEL_STEP", "0") or 0)
    if not n:
        return
    by: dict[str, list] = {}
    for it in items:
        by.setdefault(_module(it), []).append(it)
    keep = []
    for mine in by.values():
        keep += mine[:: max(1, len(mine) // n)][:n]
    items[:] = keep


def _module(item: pytest.Item) -> str:
    return item.nodeid.split("tests/", 1)[-1].split("/", 1)[0]


def shift_back(db, by: timedelta = AWAY) -> None:
    """Every date and time in the database, `by` earlier."""
    from agora.core.db import Base

    for table in Base.metadata.sorted_tables:
        cols = [c for c in table.columns if isinstance(c.type, DateTime)]
        if not cols:
            continue
        keys = list(table.primary_key.columns)
        for row in db.execute(select(*keys, *cols)).all():
            old = row[len(keys):]
            values = {c.name: v - by for c, v in zip(cols, old, strict=True) if isinstance(v, datetime) and v.year < 9000}
            if values:
                db.execute(update(table).where(*(k == v for k, v in zip(keys, row, strict=False))).values(values))
    db.commit()


def outside(db) -> dict[str, Counter]:
    """What has left for members so far."""
    from agora.core import bridge, llm
    from agora.modules.notifications.models import EmailNotice, EmailOutbox, NotificationItem, PushOutbox

    chat, social = bridge.get_chat_bridge(), bridge.get_social_bridge()
    return {
        "push": Counter(f"{r.user_id}|{(r.message or {}).get('kind')}" for r in db.scalars(select(PushOutbox))),
        "email": Counter(f"{r.user_id}|{r.kind}" for m in (EmailOutbox, EmailNotice) for r in db.scalars(select(m))),
        "unread": Counter(f"{r.user_id}|{r.kind}" for r in db.scalars(select(NotificationItem))
                          if r.read_at is None),
        # Everything Agora asked the engines and the AI to do, by name.
        "chat": Counter(c[0] for c in getattr(chat, "calls", [])),
        "social": Counter(c[0] for c in getattr(social, "calls", [])),
        "ai": Counter({"call": _asked(llm.get_llm())}),
    }


def _asked(model) -> int:
    calls = getattr(model, "calls", [])  # some tests bring a model of their own that only counts
    return calls if isinstance(calls, int) else len(calls)


def travel(db, module: str) -> dict:
    """Old data, module off for AWAY, then switched on. Returns what reached members because of that."""
    from agora.core import release
    from agora.core.ids import utcnow
    from agora.core.models import JobRun
    from agora.core.release_resume import PREFIX
    from agora.jobs import all_jobs
    from agora.worker import run_pass

    jobs = [j for j in all_jobs() if release.job_module(j) == module or j.name == "core.run_side_effects"]
    db.commit()
    shift_back(db)
    now = utcnow()
    db.query(JobRun).delete()
    db.add(JobRun(name=PREFIX + module, last_status="on" if os.environ.get("AGORA_TIMETRAVEL_RAW") else "off", last_finished_at=now - AWAY))
    db.commit()
    before = outside(db)
    db.commit()
    assert release.is_running(module), f"{module} is not running: {release.state().modules[module].reason}"
    status: dict[str, str] = {}
    for after in PASSES:
        for name, st in run_pass(now + after, jobs=jobs, threads=1).items():
            if st == "error":
                status[name] = st
    db.expire_all()
    late = outside(db)
    return {k: dict(late[k] - before[k]) for k in late} | {"errors": sorted(status)}


def _note(out: str, line: dict) -> None:
    with open(out, "a") as fh:
        fh.write(json.dumps(line) + "\n")


def with_requires(module: str) -> list[str]:
    """The module and everything it cannot run without."""
    from agora.core import release

    out = [module]
    for m in out:
        out += [r for r in release.manifest_entry(m).get("requires", ()) if r not in out]
    return out


def _alone(module: str) -> str:
    return ",".join(f"{m}=ga" for m in with_requires(module))


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item: pytest.Item) -> None:
    if os.environ.get("AGORA_TIMETRAVEL_ALONE") == "1":
        os.environ["AGORA_FEATURES_ENABLED"] = _alone(_module(item))


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item: pytest.Item):
    module = _module(item)
    out = os.environ.get("AGORA_TIMETRAVEL_OUT")
    try:
        res = yield
    except Exception as exc:
        if out:  # with ALONE: often a test that needs another feature as well
            _note(out, {"module": module, "test": item.nodeid, "failed": f"{type(exc).__name__}: {exc}"[:400]})
        raise
    if out:
        from agora.core.db import session_factory

        mine = item.funcargs.get("db")
        if mine is not None:
            mine.commit()
        db = session_factory()()
        before = os.environ.get("AGORA_FEATURES_ENABLED")
        if os.environ.get("AGORA_TIMETRAVEL_ALONE"):
            os.environ["AGORA_FEATURES_ENABLED"] = _alone(module)
        try:
            line = {"module": module, "test": item.nodeid, **travel(db, module)}
        except Exception as exc:  # noqa: BLE001 - reported per test, judged by the reader
            line = {"module": module, "test": item.nodeid, "broken": f"{type(exc).__name__}: {exc}"[:300]}
        finally:
            db.close()
            if before is None:
                os.environ.pop("AGORA_FEATURES_ENABLED", None)
            else:
                os.environ["AGORA_FEATURES_ENABLED"] = before
        _note(out, line)
        gc.collect()  # every test makes its own app; hundreds of them in one process add up to gigabytes
    return res

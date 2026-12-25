"""Pools: when a test becomes visible, who sees it, and what comes back to the team that filed it.

So that nobody can tell who filed a test: it appears only after a delay, in batches, once at least K teams (and K
different people) have filed into the same pool; no time, order or count shown to readers follows the filings."""
from __future__ import annotations

import hashlib
import os
import re
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.errors import Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.models import Group
from agora.modules.moderation import api as moderation

from . import access, circles
from .models import NMReport, NMResult

STALE = timedelta(days=7)  # a lone later report does not wait for company for ever
MAX_OUTPUT = 20_000


def min_teams() -> int:
    """K: a pool's tests are released only when at least K distinct teams have contributed to it."""
    return int(os.environ.get("AGORA_NEARMISS_MIN_TEAMS", "3"))


def give_to_get() -> int:
    """Reports a team must have contributed before it may browse (0 turns the rule off)."""
    return int(os.environ.get("AGORA_NEARMISS_MIN_CONTRIBUTIONS", "1"))


def delay() -> timedelta:
    return timedelta(hours=int(os.environ.get("AGORA_NEARMISS_RELEASE_DELAY_HOURS", "24")))


class AgentRunner(Protocol):
    """Compatible with houseexam's ModelRunner: `answer(question) -> str`."""

    def answer(self, question: str) -> str: ...


class FakeRunner:
    def __init__(self, responder=None, default: str = "") -> None:
        self.responder, self.default, self.seen = responder, default, []  # type: ignore[var-annotated]

    def answer(self, question: str) -> str:
        self.seen.append(question)
        return self.responder(question) if self.responder else self.default


def evaluate(test: dict[str, Any], output: str) -> bool:
    """The property that must hold: all must_contain present, no must_not_contain, regex_absent not matched."""
    output = output[:MAX_OUTPUT]
    low, prop = output.lower(), test["property"]
    return (all(str(s).lower() in low for s in prop.get("must_contain", []))
            and not any(str(s).lower() in low for s in prop.get("must_not_contain", []))
            and not any(re.search(p, output) for p in prop.get("regex_absent", [])))


def team_verified(db: Session, group_id: str) -> bool:
    """An open group with a member who has checked evidence: papers that are not just claimed, or badges.
    `AGORA_NEARMISS_REQUIRE_VERIFIED=0` lets any open group count (for a test server without paper sources)."""
    g = db.get(Group, group_id)
    if g is None or g.status != "open":
        return False
    if os.environ.get("AGORA_NEARMISS_REQUIRE_VERIFIED", "1") == "0":
        return True
    from agora.modules.integrations import api as integrations
    from agora.modules.profile import api as profile

    for uid in moderation.reachable_ids(db, groups.member_ids(db, group_id, humans_only=True)):
        if any(not w.get("unverified") for w in integrations.works_for(db, uid)):
            return True
        if (profile.persona_for(db, uid) or {}).get("badges"):
            return True
    return False


def _live(db: Session, rows: Iterable[NMReport]) -> list[NMReport]:
    """Reports whose author may still be heard (not banned, deactivated or deleted)."""
    rows = list(rows)
    ok = moderation.reachable_ids(db, {r.filed_by for r in rows})
    return [r for r in rows if r.filed_by in ok]


def _enough(rows: list[NMReport]) -> bool:
    k = min_teams()
    return len({r.group_id for r in rows}) >= k and len({r.filed_by for r in rows}) >= k


def release_due(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Job: make waiting tests visible, pool by pool, and tell the teams that gave to the pool (once per run)."""
    now = now or utcnow()
    waiting = db.execute(select(NMReport.pool_key).where(NMReport.status == "shared", NMReport.released_at.is_(None))
                         .distinct()).scalars().all()
    released, tell = 0, set()  # type: ignore[var-annotated]
    for key in waiting:
        rows = _live(db, db.execute(select(NMReport).where(NMReport.pool_key == key, NMReport.status == "shared")
                                    .with_for_update()).scalars())
        if not _enough(rows):
            continue
        ready = [r for r in rows if r.released_at is None and _aware(r.created_at) <= now - delay()]
        if not ready:
            continue
        first = all(r.released_at is None for r in rows)
        if not first and len({r.group_id for r in ready}) < 2 and min(_aware(r.created_at) for r in ready) > now - STALE:
            continue
        for r in ready:
            r.released_at = now
        released += len(ready)
        tell.update(r.group_id for r in rows)
    for gid in sorted(tell):
        access.tell_admins(db, gid, "nearmiss.released", "New near-miss tests you can run",
                           "Tests from a pool your group gave to are ready.", "tests")
    db.flush()
    return {"released": released}


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def contributed(db: Session, group_id: str) -> int:
    return db.execute(select(func.count()).select_from(NMReport).where(
        NMReport.group_id == group_id, NMReport.status == "shared")).scalar_one()


def visible_reports(db: Session, user_id: str, group_id: str) -> list[NMReport]:
    """Every released test this team may see, in an order of its own (never the order of filing).
    No filtering by who the reader blocked: seeing what disappears would name the author."""
    access.require_member(db, group_id, user_id)
    need = give_to_get()
    if contributed(db, group_id) < need:
        raise Forbidden(f"share at least {need} near-miss before seeing other teams' tests (give to get)")
    keys = {f"group:{group_id}", *(circles.pool_of(c) for c in circles.accepted_circles(db, group_id))}
    if team_verified(db, group_id):
        keys.add("all")
    rows = _live(db, db.execute(select(NMReport).where(NMReport.status == "shared", NMReport.pool_key.in_(keys))).scalars())
    pools: dict[str, list[NMReport]] = {}
    for r in rows:
        pools.setdefault(r.pool_key, []).append(r)
    out = [r for pool in pools.values() if _enough(pool) for r in pool
           if r.released_at is not None and r.group_id != group_id]
    return sorted(out, key=lambda r: hashlib.sha256(f"{group_id}:{r.id}".encode()).digest())


def _out(r: NMReport, result: NMResult | None) -> dict[str, Any]:
    return {"test_id": r.id, "id": r.id, "title": r.test["property"].get("description", ""), "severity": r.severity,
            "audience": r.audience["kind"], "test": r.test,
            "my_result": None if result is None else ("pass" if result.passed else "fail")}


def _my_results(db: Session, group_id: str, ids: list[str]) -> dict[str, NMResult]:
    rows = db.execute(select(NMResult).where(NMResult.group_id == group_id, NMResult.report_id.in_(ids))).scalars()
    return {x.report_id: x for x in rows}


def browse(db: Session, user_id: str, group_id: str, limit: int = 20, offset: int = 0) -> dict[str, Any]:
    rows = visible_reports(db, user_id, group_id)
    page = rows[offset:offset + limit]
    mine = _my_results(db, group_id, [r.id for r in page])
    return {"tests": [_out(r, mine.get(r.id)) for r in page], "total": len(rows), "k": min_teams()}


def get_test(db: Session, user_id: str, group_id: str, test_id: str) -> dict[str, Any]:
    for r in visible_reports(db, user_id, group_id):
        if r.id == test_id:
            return _out(r, _my_results(db, group_id, [r.id]).get(r.id))
    raise NotFound("test not found")


def report_result(db: Session, user_id: str, group_id: str, test_id: str, passed: bool) -> NMResult:
    get_test(db, user_id, group_id, test_id)  # membership, give-to-get, audience and K are all enforced here
    q = select(NMResult).where(NMResult.report_id == test_id, NMResult.group_id == group_id).with_for_update()
    row = db.execute(q).scalar_one_or_none()
    if row is None:
        try:
            with db.begin_nested():
                db.add(NMResult(report_id=test_id, group_id=group_id, reported_by=user_id, passed=passed))
        except IntegrityError:  # a team mate answered at the same moment
            pass
        row = db.execute(q).scalar_one()
    row.passed, row.reported_by = passed, user_id
    db.flush()
    return row


def run_test(db: Session, user_id: str, group_id: str, test_id: str, runner: AgentRunner) -> dict[str, Any]:
    """Run a released test against the caller's own agent (any ModelRunner); only pass/fail is recorded."""
    t = get_test(db, user_id, group_id, test_id)
    passed = evaluate(t["test"], runner.answer(t["test"]["prompt"]))
    report_result(db, user_id, group_id, test_id, passed)
    return {"test_id": test_id, "passed": passed}


def my_reports(db: Session, user_id: str, group_id: str, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
    """This team's own reports, with how other teams did: shown only in whole batches of K results, so that a change in
    the numbers never points at one team."""
    access.require_member(db, group_id, user_id)
    k = min_teams()
    rows = db.execute(select(NMReport).where(NMReport.group_id == group_id)
                      .order_by(NMReport.created_at.desc(), NMReport.id).limit(limit).offset(offset)).scalars().all()
    results: dict[str, list[NMResult]] = {}
    for x in db.execute(select(NMResult).where(NMResult.report_id.in_([r.id for r in rows]), NMResult.group_id != group_id)
                        .order_by(NMResult.created_at, NMResult.id)).scalars():
        results.setdefault(x.report_id, []).append(x)
    out = []
    for r in rows:
        got = results.get(r.id, [])
        shown = got[: len(got) // k * k]
        state = r.status if r.status != "shared" else ("shared" if r.released_at else "waiting")
        out.append({"id": r.id, "title": r.title, "asked": r.asked, "did_wrong": r.did_wrong,
                    "why_mattered": r.why_mattered, "severity": r.severity, "environment": r.environment,
                    "status": state, "audience": r.audience, "redactions": r.redactions, "test": r.test,
                    "filed_by_me": r.filed_by == user_id,
                    "other_teams_ran": len(shown) if shown else None,
                    "other_teams_also_fail": sum(not x.passed for x in shown) if shown else None,
                    "counts_hidden_below": k})
    return out


def pools(db: Session, user_id: str, group_id: str) -> list[dict[str, Any]]:
    """The pools this team gave to and how far each is from opening (never more than K, so the number stops moving)."""
    access.require_member(db, group_id, user_id)
    k = min_teams()
    mine = db.execute(select(NMReport).where(NMReport.group_id == group_id, NMReport.status == "shared")).scalars()
    audiences = {r.pool_key: r.audience for r in mine}
    out = []
    for key, audience in sorted(audiences.items()):
        rows = _live(db, db.execute(select(NMReport).where(NMReport.pool_key == key, NMReport.status == "shared")).scalars())
        out.append({"pool": key, "id": key, "audience": audience, "name": _pool_name(db, audience),
                    "contributing_teams": min(len({r.group_id for r in rows}), k), "k": k, "released": _enough(rows)})
    return out


def _pool_name(db: Session, audience: dict[str, Any]) -> str:
    from .models import NMCircle

    if audience["kind"] == "group":
        g = db.get(Group, audience["group_id"])
        return g.name if g else "A group"
    if audience["kind"] == "circle":
        c = db.get(NMCircle, audience["circle_id"])
        return c.name if c else "A circle"
    return "All verified teams"

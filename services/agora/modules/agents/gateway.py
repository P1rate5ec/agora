"""The one production path to the model (`agora.core.llm.get_llm()` is called only here).

Every call is checked, in order, against: the provider policy (`check_provider_policy`), the operator kill switch
"agents" (tripwire), the budget of each scope it is charged to (owner, group, or the system budget for calls no person or
group pays for, and always the overall limit, spendcap.py) and the rate limit. Budgets are reserved atomically before the call and settled after it (see `complete`). After the call one `Usage` row and one
audit row are written in their own short transaction: metadata only (purpose, tier, model, token counts), never
prompt or answer text. Callers keep untrusted text out of `system` (see `runtime.build_messages`).
"""
from __future__ import annotations

import hashlib
import logging
import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from fastapi import HTTPException
from sqlalchemy import event as sa_event
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from agora.core import llm as core_llm
from agora.core.db import get_engine
from agora.core.llm import FakeLLM, LLMResult, get_llm

from . import spendcap
from .failures import AIUnavailable, LLMError, unavailable
from .models import Agent, BudgetCounter, Usage

log = logging.getLogger("agora.agents.gateway")

SYSTEM_SCOPE = ("system", "system")
ZERO_RETENTION_ENV = "AGORA_LLM_ZERO_RETENTION"  # 1: a signed agreement says the provider keeps nothing
STANDARD_RETENTION_ENV = "AGORA_LLM_STANDARD_RETENTION_OK"  # 1: the operator accepts the provider's standard terms


class Paused(HTTPException):
    reason = "paused"  # `reason` is for code in other modules; the text is for people and may change

    def __init__(self) -> None:
        super().__init__(status_code=503, detail="paused by operator")


class ProviderRefused(HTTPException):
    reason = "policy"

    def __init__(self, why: str) -> None:
        super().__init__(status_code=503, detail=why)


# "provider policy" is what signedskills looks for: this material could go out with the member's consent.
SEALED = "AI provider policy: this may only go to an AI company that keeps nothing, and Agora has no such agreement yet."
NOT_CONFIRMED = "AI is not available here yet. Agora has not confirmed how the AI company handles members' text."


def agents_paused(db: Session | None) -> bool:
    """True when the operator turned on the "agents" kill switch. A missing tripwire module means "off"."""
    if db is None:
        return False
    try:
        from agora.modules.tripwire import api as tw
    except ImportError:
        return False
    switch_on = getattr(tw, "switch_on", None)
    return bool(switch_on(db, "agents")) if switch_on is not None else False


def require_not_paused(db: Session | None) -> None:
    if agents_paused(db):
        raise Paused()


def hosted_provider() -> bool:
    """True when the configured model is a real (hosted) provider rather than the in-memory fake."""
    return not isinstance(get_llm(), FakeLLM)


def check_provider_policy(confidential: bool) -> None:
    """All member content counts as confidential. A hosted provider gets none of it until the operator says which terms
    apply: AGORA_LLM_ZERO_RETENTION=1 (a signed agreement: nothing is kept) or AGORA_LLM_STANDARD_RETENTION_OK=1 (the
    provider's standard terms, which keep text for a while, are acceptable). Material a caller marks `confidential`
    (sealed secrets, unpublished questions) needs the first; the second is not enough."""
    if not hosted_provider() or os.environ.get(ZERO_RETENTION_ENV) == "1":
        return
    if os.environ.get(STANDARD_RETENTION_ENV) != "1":
        raise ProviderRefused(NOT_CONFIRMED)
    if confidential:
        raise ProviderRefused(SEALED)


# Hosted models think before they answer and the provider counts that against its output limit. The core client asks for
# that extra room itself and says how much (`request_max_tokens`); a client without it gets the room from here.
THINKING_ROOM = {"fast": 1_024, "standard": 4_096, "deep": 8_192}


def output_caps(tier: str, max_tokens: int, hosted: bool) -> tuple[int, int]:
    """(what to pass to the client, the most output one call can be billed for: the budget reserves that)."""
    if not hosted:
        return max_tokens, max_tokens
    from_core = getattr(core_llm, "request_max_tokens", None)
    if from_core is not None:
        return max_tokens, from_core(max_tokens, tier)
    cap = max_tokens + THINKING_ROOM.get(tier, THINKING_ROOM["standard"])
    return cap, cap


# ---- releasing the caller's connection during the model call (third-pass audit N22) --------------------------------
_WROTE = "agora_tx_wrote"  # Session.info flag: this transaction wrote or locked something


@sa_event.listens_for(Session, "after_transaction_end")
def _tx_end(session: Session, transaction) -> None:
    if transaction.parent is None:  # the root transaction ended (commit or rollback): nothing written any more
        session.info[_WROTE] = False


@sa_event.listens_for(Session, "after_flush")
def _tx_flushed(session: Session, flush_context) -> None:
    session.info[_WROTE] = True


@sa_event.listens_for(Session, "do_orm_execute")
def _tx_execute(state) -> None:
    stmt = state.statement
    if not state.is_select or getattr(stmt, "_for_update_arg", None) is not None:
        state.session.info[_WROTE] = True  # UPDATE/DELETE/INSERT/text() or SELECT ... FOR UPDATE: keep the connection


def release_connection(db: Session | None) -> bool:
    """End the caller's transaction before a slow model call when that is provably harmless: Postgres (not the shared
    SQLite test connection), no pending or flushed writes, no row lock, no savepoint. The read-only transaction is
    committed, which returns its pooled connection; the session opens a fresh one on its next use (expire_on_commit
    is off, so loaded objects stay usable). Returns True when released. A transaction that wrote keeps its
    connection (committing it here would commit half of the caller's work)."""
    if db is None or db.get_bind().dialect.name == "sqlite" or not db.in_transaction():
        return False
    if db.in_nested_transaction() or db.new or db.dirty or db.deleted or db.info.get(_WROTE, False):
        return False
    db.commit()
    return True


# ---- budget ledger (audit H5) ------------------------------------------------------------------------------------
@contextmanager
def _ledger(db: Session | None) -> Iterator[Session]:
    """A short transaction of its own for budget counters, usage and audit rows: it commits before the model call
    (reservation) and after it (settlement), so no row lock is held across the call and the charge survives a
    rollback of the caller's transaction. On SQLite with a caller session (tests, single-user dev) a SAVEPOINT in
    the caller's session is used instead: a second SQLite connection would block on the caller's write lock."""
    if db is not None and db.get_bind().dialect.name == "sqlite":
        with db.begin_nested():
            yield db
        return
    bind = db.get_bind() if db is not None else get_engine()
    shared = isinstance(getattr(bind, "pool", None), StaticPool)  # in-memory SQLite: one connection for everyone
    s = Session(bind=bind, expire_on_commit=False)
    try:
        yield s
        s.commit()
    except BaseException:
        s.commit() if shared else s.rollback()  # a rollback of the shared connection would undo the caller's work
        raise
    finally:
        s.close()


def _periods() -> tuple[str, str]:
    from .runtime import _now

    now = _now()
    return f"d:{now.date().isoformat()}", f"m:{now.strftime('%Y-%m')}"


def _counter_id(s: Session, scope_type: str, scope_id: str, period: str, used: Callable[[], dict]) -> str:
    cond = (BudgetCounter.scope_type == scope_type, BudgetCounter.scope_id == scope_id, BudgetCounter.period == period)
    found = s.scalar(select(BudgetCounter.id).where(*cond))
    if found:
        return found
    seed = used()
    row = BudgetCounter(scope_type=scope_type, scope_id=scope_id, period=period, tokens=seed["tokens"], usd=seed["usd"])
    try:
        with s.begin_nested():
            s.add(row)
            s.flush()
    except IntegrityError:  # created concurrently
        return s.scalar(select(BudgetCounter.id).where(*cond))
    return row.id


def _adjust(s: Session, ids: list[str], tokens: int, usd: float) -> None:
    """`ids` in the order `reserve` took them, one row at a time: the same lock order everywhere, so no deadlock."""
    for cid in ids if tokens or usd else ():
        s.execute(update(BudgetCounter).where(BudgetCounter.id == cid)
                  .values(tokens=BudgetCounter.tokens + tokens, usd=BudgetCounter.usd + usd)
                  .execution_options(synchronize_session=False))


def reserve(db: Session | None, limits: dict[tuple[str, str], dict], tokens: int, usd: float) -> list[str]:
    """Atomically reserve `tokens`/`usd` against every scope's daily and monthly limit (conditional UPDATE). Either
    every counter is charged or none is (BudgetExceeded). Returns the counter ids to settle later."""
    from . import runtime as rt

    day, month = _periods()
    applied: list[str] = []
    failed: tuple[str, str] | None = None
    with _ledger(db) as s:
        # A fixed lock order: no deadlock between concurrent calls. The overall limit, which every call shares, comes last.
        for scope_type, scope_id in sorted(limits, key=lambda x: (x == spendcap.SCOPE, x)):
            lim = limits[(scope_type, scope_id)]
            for name, period, key in (("daily", day, "day"), ("monthly", month, "month")):
                max_tok, max_usd = lim[f"{name}_tokens"], lim[f"{name}_usd"]
                cid = _counter_id(s, scope_type, scope_id, period,
                                  lambda t=scope_type, i=scope_id, k=key: rt.usage_totals(s, t, i)[k])
                res = s.execute(update(BudgetCounter)
                                .where(BudgetCounter.id == cid, BudgetCounter.tokens + tokens <= max_tok,
                                       BudgetCounter.usd + usd <= max_usd)
                                .values(tokens=BudgetCounter.tokens + tokens, usd=BudgetCounter.usd + usd)
                                .execution_options(synchronize_session=False))
                if res.rowcount != 1:
                    failed = (name, scope_type)
                    break
                applied.append(cid)
            if failed:
                break
        if failed:
            _adjust(s, applied, -tokens, -usd)
    if failed:
        raise rt.BudgetExceeded(*failed)
    return applied


def _call_model(system: str, messages: list[dict[str, str]], max_tokens: int, tier: str) -> LLMResult:
    """The model call. Any failure becomes `AIUnavailable`; an unexpected one is logged by type (never its text, which
    could quote the prompt)."""
    try:
        return get_llm().complete(system, messages, max_tokens=max_tokens, tier=tier)
    except AIUnavailable:
        raise
    except Exception as exc:
        if not isinstance(exc, LLMError):
            log.error("unexpected model client error: %s", type(exc).__name__)
        raise unavailable(exc) from exc


def complete(db: Session | None, *, purpose: str, system: str, messages: list[dict[str, str]], tier: str = "standard",
             owner_id: str | None = None, group_id: str | None = None, agent: Agent | None = None,
             actor_id: str | None = None, max_tokens: int = 1024, confidential: bool = False, count_rate: bool = True,
             asker_group: bool = False) -> str:
    """Budget-checked, rate-limited, audited model call. Raises 503 when paused or refused by provider policy, 429 when
    over budget or rate limit, `AIUnavailable` (503, or 422 for a refusal) when the model gave no usable answer.

    Budget (audit H5): the estimated maximum (prompt estimate + output cap) is RESERVED atomically before the call
    in a short transaction of its own, then settled to the actual usage after it (or released if the call fails).
    The Usage and audit rows are written in that own transaction too, so they survive a rollback of the caller.
    `db=None` (callers handed no session: sealed referee runner, Field Verdict runner) uses fresh sessions for the
    kill switch, rate limit and budget, so those calls are budgeted too. The caller's own connection, when it has
    one, is released before the model call when its transaction wrote nothing (`release_connection`, third-pass
    N22); a transaction that wrote keeps it (we must not commit half of its work). No row lock is held across the
    call, and the model call itself is bounded by AGORA_LLM_TIMEOUT_SECONDS.
    `count_rate=False`: a further call of a bounded job that already took its slot (`ratelimit.take`).
    `asker_group=True`: `actor_id` also has a personal share of the group's budget.
    """
    from . import ratelimit
    from . import runtime as rt

    tier = tier if tier in rt.TIERS else "standard"
    check_provider_policy(confidential)
    is_system = not owner_id and not group_id
    scopes = ([("owner", owner_id)] if owner_id else []) + ([("group", group_id)] if group_id else [])
    if asker_group and group_id and actor_id:
        scopes.append(("asker", hashlib.sha256(f"{group_id}:{actor_id}".encode()).hexdigest()))
    if is_system:
        scopes = [SYSTEM_SCOPE]
    scopes.append(spendcap.SCOPE)
    if db is None:
        with _ledger(None) as s:
            require_not_paused(s)
            limits = {(t, i): rt.budget_for(s, t, i) for t, i in scopes}
    else:
        require_not_paused(db)
        limits = {(t, i): rt.budget_for(db, t, i) for t, i in scopes}
        release_connection(db)  # N22: no pooled connection is held for the ~minutes of the model call
    ask_for, cap = output_caps(tier, max_tokens, hosted_provider())
    est_in = (sum(len(m["content"]) for m in messages) + len(system)) // 4
    est_tokens, est_usd = est_in + cap, rt.estimate_cost(tier, est_in, cap)
    try:
        counters = reserve(db, limits, est_tokens, est_usd)
    except rt.BudgetExceeded as exc:
        if exc.scope == spendcap.SCOPE[0]:
            spendcap.watch(db, refused=exc.period)
        raise
    if count_rate:
        try:
            ratelimit.take(db, ratelimit.key_for(agent.id if agent else None, owner_id, purpose))
        except BaseException:
            with _ledger(db) as s:
                _adjust(s, counters, -est_tokens, -est_usd)
            raise
    result: LLMResult | None = None
    failure = "error"
    try:
        result = _call_model(system, messages, ask_for, tier)
        failure = "" if (result.text or "").strip() else "empty"
    except AIUnavailable as exc:
        failure = exc.kind
        if exc.input_tokens or exc.output_tokens:  # a refused or cut-off answer is still billed by the provider
            result = LLMResult("", exc.input_tokens, exc.output_tokens, exc.model or tier)
        raise
    finally:
        # Settle whatever happened: a failed call gives its reservation back, minus what was really used.
        used_in, used_out = (result.input_tokens, result.output_tokens) if result is not None else (0, 0)
        cost = rt.estimate_cost(result.model if rt.price_key(result.model) else tier, used_in, used_out) if result is not None else 0.0
        with _ledger(db) as s:
            _adjust(s, counters, used_in + used_out - est_tokens, cost - est_usd)
            if result is not None:
                s.add(Usage(owner_id=owner_id, group_id=group_id, agent_id=agent.id if agent else None, purpose=purpose[:64],
                            model=result.model[:64], input_tokens=used_in, output_tokens=used_out, cost_usd=cost))
            detail = {"purpose": purpose, "tier": tier, "system_budget": is_system, "unbound": db is None}
            if result is not None:
                detail |= {"model": result.model, "tokens": used_in + used_out}
            rt.audit(s, agent, "llm.failed" if failure else "llm.call", actor_id=actor_id, group_id=group_id,
                     owner_id=owner_id, detail=detail | ({"why": failure} if failure else {}))
        if result is not None:
            spendcap.watch(db)
    if failure:
        raise AIUnavailable(failure, retryable=True)
    return result.text.strip()

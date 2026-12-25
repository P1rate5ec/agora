"""Agents, tokens, authentication, audit and limits for bring-your-own agents."""
from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.auth import Principal, age_passed
from agora.core.errors import BadRequest, NotFound
from agora.core.ids import utcnow
from agora.core.models import User

from .models import ByoAgent, ByoAudit, ByoToken
from .plans import DEFAULT_PLAN, PLANS, limits_for

# scope -> (short name, what it lets the AI do) as the member reads it on the consent screen, in display order.
_SCOPES: dict[str, tuple[str, str]] = {
    "people.search": ("Find people", "Search public profiles to find people for you"),
    "search.read": ("Search Agora", "Search public groups, public posts and papers for you"),
    "questions.read": ("Read the question forum", "Search and read questions and answers open to all members, from people who share with AI"),
    "groups.read": ("Read chosen groups", "Read new messages in the groups you pick, from members who agreed to AI"),
    "groups.post": ("Post in chosen groups", ("Post AI-labelled messages, without asking you each time, in groups you pick that allow it. "
                                              "For an hour after it reads what other people wrote, its posts wait for your OK")),
    "profile.read": ("Read your shared profile", "Read the profile fields you chose to share with AI"),
    "connect.draft": ("Draft connect requests", "Write connect requests for you to approve. It can never send them"),
    "drafts.write": ("Draft posts and answers", "Write posts, questions and answers for you to approve before they go out"),
    "approvals.read": ("See waiting drafts", "See what is waiting for your approval"),
    "notifications.read": ("Count your notifications", "See how many notifications you have and of what kind, never their text"),
    "connections.read": ("See your connections", "See who you are connected with (pen names only)"),
    "requests.read": ("See your connect requests", "See your open connect requests and who they are with"),
    "terms.read": ("Read standing terms", "Read the terms people and groups publish for AI agents"),
    "a2a.handshake": ("Compare interests with other AIs", "Tell another member's AI about your interests and learn what you share"),
}
SCOPES = tuple(_SCOPES)
SCOPE_TEXT = {k: v[1] for k, v in _SCOPES.items()}
# Acts without asking each time, tells others about the member, or shows who the member knows: never pre-ticked, never
# given unless the member ticked it. The server says so (`sensitive`), so no client has to know the list.
SENSITIVE_SCOPES = frozenset({"groups.post", "a2a.handshake", "connections.read", "requests.read"})
# What an AI app asks for by default when a member connects it with "Connect your AI".
DEFAULT_SCOPES = tuple(s for s in SCOPES if s not in SENSITIVE_SCOPES)


def scope_info(scope: str) -> dict:
    label, text = _SCOPES[scope]
    return {"scope": scope, "label": label, "text": text, "default": scope in DEFAULT_SCOPES, "sensitive": scope in SENSITIVE_SCOPES}


TOKEN_PREFIX = "agt_"
MAX_TOKEN_DAYS = 365
# The free (individual) plan's limits, the same dict object as plans.PLANS["individual"]. Live limits per owner come
# from plans.limits_for(db, owner_id), which picks the owner's plan.
LIMITS = PLANS[DEFAULT_PLAN]
# Tools that put something in front of a person: each has its own daily cap (`drafts_per_day`).
DRAFT_TOOLS = ("draft_connect_request", "draft_group_post", "draft_question", "draft_answer", "draft_home_post", "prescreen_person")


@dataclass
class AgentPrincipal(Principal):
    """Principal of an external agent, with the scopes of the token it used."""

    scopes: frozenset[str] = field(default_factory=frozenset)
    agent_id: str = ""
    owner_id: str = ""
    token_id: str = ""


def saved(db: Session, value: Any) -> Any:
    """Commit, then answer. FastAPI ends the request's transaction after the response is on its way, and an AI app uses
    a new token (or a member expects a removed one to be dead) within milliseconds. Routes only; services flush."""
    db.commit()
    return value


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _aware(dt: datetime | None) -> datetime | None:
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=utcnow().tzinfo)
    return dt


def create_agent(db: Session, owner_id: str, name: str, description: str = "") -> ByoAgent:
    name = name.strip()
    if not name:
        raise BadRequest("name required")
    active = db.execute(select(func.count(ByoAgent.id)).where(ByoAgent.owner_id == owner_id, ByoAgent.status == "active")).scalar_one()
    if active >= limits_for(db, owner_id)["max_agents"]:
        raise BadRequest("you have reached the number of connected AI agents for your plan; revoke one first")
    user = User(display_name=f"{name} (AI)", is_agent=True, owner_user_id=owner_id, status="active")
    db.add(user)
    db.flush()
    agent = ByoAgent(user_id=user.id, owner_id=owner_id, name=name, description=description[:1000])
    db.add(agent)
    db.flush()
    audit(db, agent.id, owner_id, "agent.created")
    return agent


def get_owned(db: Session, owner_id: str, agent_id: str) -> ByoAgent:
    a = db.get(ByoAgent, agent_id)
    if a is None or a.owner_id != owner_id:
        raise NotFound("agent not found")
    return a


def issue_token(db: Session, agent: ByoAgent, scopes: list[str], expires_in_days: int = 90, label: str = "") -> tuple[ByoToken, str]:
    bad = [s for s in scopes if s not in SCOPES]
    if bad or not scopes:
        raise BadRequest(f"scopes must be a non-empty subset of {', '.join(SCOPES)}")
    if agent.status != "active":
        raise BadRequest("agent is revoked")
    if not 1 <= expires_in_days <= MAX_TOKEN_DAYS:
        raise BadRequest(f"expires_in_days must be 1 to {MAX_TOKEN_DAYS}")
    secret = TOKEN_PREFIX + secrets.token_urlsafe(32)
    tok = ByoToken(agent_id=agent.id, owner_id=agent.owner_id, token_hash=_hash(secret), prefix=secret[:8], label=label[:100],
                   scopes=sorted(set(scopes)), expires_at=utcnow() + timedelta(days=expires_in_days))
    db.add(tok)
    db.flush()
    audit(db, agent.id, agent.owner_id, "token.created", detail={"token_id": tok.id, "scopes": tok.scopes})
    return tok, secret


def revoke_token(db: Session, owner_id: str, token_id: str) -> ByoToken:
    tok = db.get(ByoToken, token_id)
    if tok is None or tok.owner_id != owner_id:
        raise NotFound("token not found")
    if tok.revoked_at is None:
        tok.revoked_at = utcnow()
        audit(db, tok.agent_id, owner_id, "token.revoked", detail={"token_id": tok.id})
    db.flush()
    return tok


def revoke_agent(db: Session, owner_id: str, agent_id: str) -> ByoAgent:
    a = get_owned(db, owner_id, agent_id)
    _revoke(db, a)
    return a


def _revoke(db: Session, a: ByoAgent) -> None:
    now = utcnow()
    if a.status != "revoked":
        a.status, a.revoked_at = "revoked", now
        u = db.get(User, a.user_id)
        if u is not None:
            u.status = "deleted"  # an agent identity can no longer authenticate anywhere
        audit(db, a.id, a.owner_id, "agent.revoked")
        events.publish(db, "byoagent.revoked", {"agent_id": a.id, "owner_id": a.owner_id})
    for t in db.execute(select(ByoToken).where(ByoToken.agent_id == a.id, ByoToken.revoked_at.is_(None))).scalars():
        t.revoked_at = now
    db.flush()


def revoke_all_for_owner(db: Session, owner_id: str) -> int:
    agents = list(db.execute(select(ByoAgent).where(ByoAgent.owner_id == owner_id)).scalars())
    for a in agents:
        _revoke(db, a)
    return len(agents)


def authenticate(db: Session, token: str) -> AgentPrincipal | None:
    if not token or not token.startswith(TOKEN_PREFIX) or len(token) > 200:
        return None
    row = db.execute(select(ByoToken).where(ByoToken.token_hash == _hash(token))).scalar_one_or_none()
    if row is None or not hmac.compare_digest(row.token_hash, _hash(token)):
        return None
    now = utcnow()
    exp = _aware(row.expires_at)
    if row.revoked_at is not None or (exp is not None and exp <= now):
        return None
    agent = db.get(ByoAgent, row.agent_id)
    if agent is None or agent.status != "active":
        return None
    owner, user = db.get(User, agent.owner_id), db.get(User, agent.user_id)
    # Audit N17: only an ACTIVE owner's agents work (deactivated, pending deletion, banned or deleted -> refused).
    if owner is None or owner.status != "active" or user is None or user.status != "active":
        return None
    if not age_passed(owner):  # third-pass N5: an owner without a passed age check gets no agent access either
        return None
    scopes = frozenset(row.scopes or [])
    if row.oauth_grant_id:  # issued through "Connect your AI": only valid under the member's CURRENT consent
        from .models import OAuthGrant

        grant = db.get(OAuthGrant, row.oauth_grant_id)
        if (grant is None or grant.revoked_at is not None or grant.version != row.oauth_grant_version
                or grant.agent_id != agent.id or grant.owner_id != agent.owner_id):
            return None
        scopes &= frozenset(grant.scopes or [])
        if not scopes:
            return None
    row.last_used_at = agent.last_used_at = now
    db.flush()
    return AgentPrincipal(user_id=user.id, roles=set(), is_agent=True, scopes=scopes,
                          agent_id=agent.id, owner_id=agent.owner_id, token_id=row.id)


def audit(db: Session, agent_id: str | None, owner_id: str | None, action: str, outcome: str = "ok", detail: dict | None = None) -> None:
    db.add(ByoAudit(agent_id=agent_id, owner_id=owner_id, action=action, outcome=outcome, detail=detail or {}))
    db.flush()


def _count(db: Session, since: datetime, **where: str) -> int:
    stmt = select(func.count(ByoAudit.id)).where(ByoAudit.created_at >= since)
    for k, v in where.items():
        stmt = stmt.where(getattr(ByoAudit, k) == v)
    return db.execute(stmt).scalar_one()


def _one_at_a_time(db: Session, agent_id: str) -> None:
    """Postgres: an agent's posts and drafts are counted one after the other, so parallel calls cannot pass a cap."""
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"byoagent.write:{agent_id}"})


def check_limits(db: Session, p: AgentPrincipal, action: str) -> str | None:
    """None when allowed, else the reason. Counts calls (any outcome) so denied spam also trips the limit."""
    now = utcnow()
    if action == "post_group_message" or action in DRAFT_TOOLS:
        _one_at_a_time(db, p.agent_id)
    lim = limits_for(db, p.owner_id)
    if _count(db, now - timedelta(minutes=1), agent_id=p.agent_id, action="call") >= lim["agent_per_minute"]:
        return "rate limit: too many calls per minute for this agent"
    if _count(db, now - timedelta(days=1), owner_id=p.owner_id, action="call") >= lim["owner_per_day"]:
        return "budget: daily call budget for this owner's agents is used up"
    if action == "post_group_message" and _count(db, now - timedelta(hours=1), agent_id=p.agent_id, action="tool.post_group_message") >= lim["posts_per_hour"]:
        return "rate limit: too many posts per hour"
    if action in DRAFT_TOOLS and _count(db, now - timedelta(days=1), agent_id=p.agent_id, action=f"tool.{action}") >= lim["drafts_per_day"]:
        return "rate limit: too many drafts per day"
    return None

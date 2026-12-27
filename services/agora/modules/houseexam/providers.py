"""Which AI models may see an exam: the catalogue a group picks from, its own endpoints, and the checks made before
every single question is sent (approval, the group's AI setting, the server's own setup)."""
from __future__ import annotations

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from agora.core import release
from agora.core.config import get_settings
from agora.core.crypto import open_secret, seal_secret
from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.groups import get_group
from agora.core.ids import utcnow

from . import outbound
from .models import Endpoint, Exam
from .runners import TIERS, BuiltinTierRunner, EndpointRunner, FakeRunner, ModelRunner

GROUP_SERVER = "group_server"  # not a runner: the group downloads the questions and runs them itself
MAX_ENDPOINTS = 20
TIER_NAMES = {"fast": "Agora's built-in AI, fast", "standard": "Agora's built-in AI, standard",
              "deep": "Agora's built-in AI, most careful"}
HUMANS_ONLY = "this group is set to people only, so no AI may see its questions. A group admin can change that in the group's settings"
_runner_overrides: dict[str, ModelRunner] = {}


def set_runner_override(provider: str, runner: ModelRunner | None) -> None:
    """Tests and local development: force the runner used for a provider id."""
    if runner is None:
        _runner_overrides.pop(provider, None)
    else:
        _runner_overrides[provider] = runner


def default_providers() -> list[str]:
    """Nothing is approved until an admin says so. Outside production the test model is, for local work and tests."""
    return [] if get_settings().is_production else ["fake"]


def builtin_problem() -> str:
    """Why the built-in AI cannot answer on this server, or ""."""
    if not release.is_running("agents"):
        return "Agora's built-in AI is not switched on here"
    if get_settings().is_production and release.provider_modes().get("llm") == "fake":
        return "no AI service is connected to Agora yet"
    return ""


def endpoints(db: Session, group_id: str) -> list[Endpoint]:
    return list(db.scalars(select(Endpoint).where(Endpoint.group_id == group_id, Endpoint.removed_at.is_(None))
                           .order_by(Endpoint.created_at)))


def get_endpoint(db: Session, group_id: str, endpoint_id: str) -> Endpoint:
    ep = db.get(Endpoint, endpoint_id)
    if ep is None or ep.group_id != group_id or ep.removed_at is not None:
        raise NotFound("endpoint not found")
    return ep


def endpoint_dict(ep: Endpoint) -> dict:
    """For group admins. The key itself is never returned, only whether one is stored."""
    return {"id": ep.id, "provider": f"endpoint:{ep.id}", "label": ep.label, "model": ep.model,
            "api_style": ep.api_style, "base_url": ep.base_url, "has_key": bool(ep.secret)}


def catalogue(db: Session, exam: Exam) -> list[dict]:
    """Every model source the group can choose from, with whether it is approved and why it may not work now."""
    closed = HUMANS_ONLY if get_group(db, exam.group_id).ai_policy == "humans_only" else ""
    approved = set(exam.approved_providers or [])
    rows = [(f"builtin:{t}", TIER_NAMES[t], "builtin", closed or builtin_problem()) for t in TIERS]
    rows += [(f"endpoint:{e.id}", e.label, "endpoint", closed) for e in endpoints(db, exam.group_id)]
    rows.append((GROUP_SERVER, "A model on our own server", GROUP_SERVER, ""))
    if not get_settings().is_production:
        rows.append(("fake", "Test model (development only)", "fake", ""))
    return [{"id": i, "name": n, "kind": k, "approved": i in approved, "available": not why, "why_not": why}
            for i, n, k, why in rows]


def check_known(db: Session, group_id: str, provider: str) -> None:
    """BadRequest/NotFound unless `provider` is something this group could really use."""
    kind, _, rest = provider.partition(":")
    if provider == GROUP_SERVER:
        return
    if provider == "fake":
        if get_settings().is_production:
            raise BadRequest("the fake model is for dev and tests only; choose the built-in AI or a model of your own")
        return
    if kind == "builtin" and rest in TIERS:
        return
    if kind == "endpoint":
        get_endpoint(db, group_id, rest)
        return
    raise BadRequest("unknown provider")


def clean_providers(db: Session, group_id: str, providers: list[str]) -> list[str]:
    out = list(dict.fromkeys(providers))
    for p in out:
        check_known(db, group_id, p)
    return out


def name_of(db: Session, provider: str) -> str:
    kind, _, rest = provider.partition(":")
    if kind == "builtin":
        return TIER_NAMES.get(rest, "Agora's built-in AI")
    if kind == "endpoint":
        ep = db.get(Endpoint, rest)
        return ep.label if ep else "A model the group removed"
    return {GROUP_SERVER: "Our own server", "fake": "Test model"}.get(provider, "Unknown")


def _stand_in(provider: str) -> bool:
    """A test model in place of a real one: tests and local development only."""
    return (provider in _runner_overrides or provider == "fake") and not get_settings().is_production


def refusal(db: Session, exam: Exam, provider: str) -> str:
    """Why this provider may not see this exam's questions right now, or "". Asked again before every question."""
    if provider not in (exam.approved_providers or []):
        return "this provider is not approved by the group to see exam items"
    group = get_group(db, exam.group_id)
    if group.status == "archived":
        return "this group is archived"
    if _stand_in(provider):
        return ""
    if group.ai_policy == "humans_only":
        return HUMANS_ONLY
    return builtin_problem() if provider.startswith("builtin:") else ""


def make_runner(db: Session, exam: Exam, user_id: str, provider: str) -> ModelRunner:
    if provider in _runner_overrides and _stand_in(provider):
        return _runner_overrides[provider]
    check_known(db, exam.group_id, provider)
    kind, _, rest = provider.partition(":")
    if kind == "fake":
        return FakeRunner()
    if kind == "builtin":
        return BuiltinTierRunner(db, user_id, exam.group_id, rest)
    if kind == "endpoint":
        ep = get_endpoint(db, exam.group_id, rest)
        return EndpointRunner(ep.id, ep.api_style, ep.base_url, ep.model, open_secret(ep.secret) or "")
    raise BadRequest("download the questions and run this one on your own server")


def add_endpoint(db: Session, group_id: str, user_id: str, *, label: str, api_style: str, base_url: str, model: str,
                 api_key: str = "") -> Endpoint:
    if api_style not in ("openai", "anthropic"):
        raise BadRequest("api_style must be openai or anthropic")
    if not label.strip() or not model.strip():
        raise BadRequest("give the model a name")
    if len(endpoints(db, group_id)) >= MAX_ENDPOINTS:
        raise Conflict("this group already has the most endpoints it can have; remove one first")
    key = api_key.strip()
    if any(ord(c) < 33 or ord(c) > 126 for c in key):  # a line break here would smuggle in a second header
        raise BadRequest("the access key has characters a key cannot have")
    ep = Endpoint(group_id=group_id, label=label.strip()[:120], api_style=api_style,
                  base_url=outbound.clean_base_url(base_url), model=model.strip()[:120],
                  secret=seal_secret(key) if key else "", created_by=user_id)
    db.add(ep)
    db.flush()
    return ep


def remove_endpoint(db: Session, group_id: str, endpoint_id: str) -> None:
    """The key is erased and every approval of this endpoint is withdrawn, so a run in progress stops too."""
    ep = get_endpoint(db, group_id, endpoint_id)
    ep.secret, ep.removed_at = "", utcnow()
    provider = f"endpoint:{ep.id}"
    for exam in db.scalars(select(Exam).where(Exam.group_id == group_id).with_for_update()):
        if provider in (exam.approved_providers or []):
            exam.approved_providers = [p for p in exam.approved_providers if p != provider]
    db.flush()


def check_endpoint(ep: Endpoint) -> dict:
    """Send one harmless question (never an exam item) to see whether the endpoint answers."""
    runner = EndpointRunner(ep.id, ep.api_style, ep.base_url, ep.model, open_secret(ep.secret) or "")
    try:
        text = runner.answer("Reply with the single word: ready")
    except outbound.EndpointError as exc:
        return {"ok": False, "message": str(exc)}
    return {"ok": bool(text.strip()), "message": "" if text.strip() else "the model sent an empty answer"}


def forget_user(db: Session, user_id: str) -> None:
    db.execute(update(Endpoint).where(Endpoint.created_by == user_id).values(created_by="deleted"))


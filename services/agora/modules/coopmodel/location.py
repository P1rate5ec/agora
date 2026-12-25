"""Where a round is trained. Agora trains nothing itself: a round is planned through a feature that exists, or not at
all. Each adapter answers three questions about one place:

- `check`: can this round run there now, and if not, why (plain words, shown before a vote is opened);
- `plan`: prepare it when the vote has passed (Neutral Ground: propose the session) and say what people do next;
- `verify`: does Agora itself hold proof that this exact file came out of that place.

| kind | through | who starts the training | proof |
|---|---|---|---|
| `workspace` | `workspaces.api` | the members, on the server of the group that proposes the round | none: another group must check the file |
| `neutral_ground` | `neutralground.api` | an admin of one of the two groups, in the session | an output both groups signed off |
| `ftlab` | `ftlabs.api` | the lab's staff, in the engagement | a finished job that recorded the file |

There is no fallback. `FakeTrainingLocation` exists for tests only: nothing selects it, and in production it can be
neither installed nor used. A stand-in provider behind one of the real features (in-memory Neutral Ground, fake lab
backend, fake server) is refused in production and marks the round `simulated` everywhere else."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from fastapi import HTTPException
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.config import get_settings, selected_fakes
from agora.core.errors import BadRequest, Conflict

KINDS = ("workspace", "neutral_ground", "ftlab")
NOT_SET_UP = "No training location is set up"


@dataclass(frozen=True)
class RoundPlan:
    """What an adapter gets to know: groups, hashes and names. Never data."""

    coop_id: str
    coop_name: str
    council_group_id: str
    number: int
    proposer_id: str
    proposer_group_id: str
    group_ids: tuple[str, ...]  # groups whose data the round uses
    dataset_hashes: tuple[str, ...]
    base_model: str
    ref: str = ""


@dataclass(frozen=True)
class Planned:
    ref: str
    host_group_id: str = ""
    simulated: bool = False


@dataclass(frozen=True)
class Readiness:
    ready: bool
    reason: str = ""
    simulated: bool = False
    detail: dict[str, Any] = field(default_factory=dict)


class TrainingLocation(Protocol):
    def check(self, db: Session, plan: RoundPlan) -> Readiness: ...

    def plan(self, db: Session, plan: RoundPlan) -> Planned:
        """Called once, when the vote has passed. Raises an HTTP error when it cannot be prepared."""
        ...

    def verify(self, db: Session, job_ref: str, sha256: str, group_ids: list[str]) -> dict[str, Any] | None:
        """Evidence {"kind", ...} when Agora holds proof for this file; None when only people can tell."""
        ...


def _no(reason: str) -> Readiness:
    return Readiness(False, f"{NOT_SET_UP}: {reason}")


def _stand_in(key: str) -> bool:
    return key in selected_fakes(get_settings())


def _standing(simulated: bool, what: str) -> Readiness:
    if simulated and get_settings().is_production:
        return _no(f"{what} on this Agora is a test stand-in that cannot run anything")
    return Readiness(True, simulated=simulated)


class WorkspaceLocation:
    """The private server of the group that proposes the round (or the council's own). Agora cannot start or watch a
    job there: the server and its keys belong to the group."""

    def _host(self, db: Session, p: RoundPlan) -> tuple[str, dict[str, Any] | None]:
        from agora.modules.workspaces import api as workspaces

        # Only the proposer's own group (or the council): nobody volunteers another group's server.
        for gid in (p.ref,) if p.ref else (p.proposer_group_id, p.council_group_id):
            if gid not in (p.proposer_group_id, p.council_group_id):
                raise BadRequest("you can only offer your own group's server")
            ws = workspaces.workspace_for_group(db, gid)
            if ws:
                return gid, ws
        return "", None

    def check(self, db: Session, plan: RoundPlan) -> Readiness:
        gid, ws = self._host(db, plan)
        if ws is None:
            return _no("your group has no private server")
        if ws.get("state") not in ("active", "low_balance"):
            return _no("your group's private server is not running")
        r = _standing(ws.get("provider") == "fake", "the private server")
        return Readiness(r.ready, r.reason, r.simulated, {"host_group_id": gid, "ref": str(ws["id"])})

    def plan(self, db: Session, plan: RoundPlan) -> Planned:
        r = _require(self.check(db, plan))
        return Planned(r.detail["ref"], r.detail["host_group_id"], r.simulated)

    def verify(self, db: Session, job_ref: str, sha256: str, group_ids: list[str]) -> dict[str, Any] | None:
        return None


class NeutralGroundLocation:
    """A Neutral Ground session between the two groups whose data is used."""

    def _other(self, p: RoundPlan) -> str | None:
        rest = [g for g in p.group_ids if g != p.proposer_group_id]
        return rest[0] if len(p.group_ids) == 2 and len(rest) == 1 else None

    def check(self, db: Session, plan: RoundPlan) -> Readiness:
        other = self._other(plan)
        if other is None:
            return _no("Neutral Ground works between exactly two groups, and yours must be one of the two with data in the round")
        me = groups.membership(db, plan.proposer_group_id, plan.proposer_id)
        if me is None or me.role != "admin":
            return _no("only an admin of your group can open a Neutral Ground session")
        if groups.is_member(db, other, plan.proposer_id):
            return _no("the person who opens a Neutral Ground session cannot belong to both groups")
        return _standing(_stand_in("neutralground"), "Neutral Ground")

    def plan(self, db: Session, plan: RoundPlan) -> Planned:
        from agora.modules.neutralground import api

        r = _require(self.check(db, plan))
        s = api.open_session(db, plan.proposer_group_id, str(self._other(plan)), plan.proposer_id,
                             f"{plan.coop_name}: training round {plan.number}",
                             {"coop_id": plan.coop_id, "round": plan.number, "dataset_sha256": list(plan.dataset_hashes)})
        simulated = r.simulated or s.get("provider") == "fake"
        _require(_standing(simulated, "Neutral Ground"))
        return Planned(str(s["session_id"]), plan.proposer_group_id, simulated)

    def verify(self, db: Session, job_ref: str, sha256: str, group_ids: list[str]) -> dict[str, Any] | None:
        from agora.modules.neutralground import api

        s = api.session_status(db, job_ref)
        _require(_standing(s.get("provider") == "fake", "Neutral Ground"))
        for e in s.get("exports") or []:
            if e.get("sha256") == sha256 and e.get("status") == "released":
                return {"kind": "neutral_ground", "session_id": job_ref, "export_id": e.get("export_id"),
                        "seal_id": e.get("seal_id"), "signed_by_groups": e.get("signed_by_groups") or []}
        raise Conflict("Neutral Ground has no output with this fingerprint that both groups signed off. "
                       "Sign the export there first.")


class FtlabLocation:
    """A fine-tuning lab engagement of the group that proposes the round."""

    def _engagement(self, db: Session, ref: str) -> dict[str, Any] | None:
        from agora.modules.ftlabs import api

        return api.engagement_summary(db, ref) if ref else None

    def check(self, db: Session, plan: RoundPlan) -> Readiness:
        e = self._engagement(db, plan.ref)
        if e is None or e.get("group_id") not in (plan.proposer_group_id, plan.council_group_id):
            return _no("choose one of your own group's agreed lab engagements")
        if e.get("status") not in ("agreed", "training"):
            return _no("the lab engagement is not agreed, or is already finished")
        r = _standing(_stand_in("ftlabs"), "the fine-tuning lab")
        return Readiness(r.ready, r.reason, r.simulated, {"host_group_id": e["group_id"]})

    def plan(self, db: Session, plan: RoundPlan) -> Planned:
        r = _require(self.check(db, plan))
        return Planned(plan.ref, r.detail["host_group_id"], r.simulated)

    def verify(self, db: Session, job_ref: str, sha256: str, group_ids: list[str]) -> dict[str, Any] | None:
        for j in (self._engagement(db, job_ref) or {}).get("jobs") or []:
            if (j.get("result") or {}).get("weights_sha256") == sha256:
                return {"kind": "ftlab", "engagement_id": job_ref, "job_id": j.get("id")}
        raise Conflict("The lab has no finished job that recorded a model with this fingerprint.")


class FakeTrainingLocation:
    """Tests only. See `set_location`."""

    is_fake = True

    def __init__(self) -> None:
        self.jobs: list[dict[str, Any]] = []
        self.proof: dict[str, Any] | None = None

    def check(self, db: Session, plan: RoundPlan) -> Readiness:
        return Readiness(True, simulated=True)

    def plan(self, db: Session, plan: RoundPlan) -> Planned:
        ref = f"fake-job-{plan.coop_id[:6]}-{plan.number}"
        self.jobs.append({"ref": ref, "hashes": list(plan.dataset_hashes), "base_model": plan.base_model})
        return Planned(ref, plan.proposer_group_id, True)

    def verify(self, db: Session, job_ref: str, sha256: str, group_ids: list[str]) -> dict[str, Any] | None:
        return self.proof


_REAL: dict[str, TrainingLocation] = {"workspace": WorkspaceLocation(), "neutral_ground": NeutralGroundLocation(),
                                      "ftlab": FtlabLocation()}
_MODULES = {"workspace": "workspaces", "neutral_ground": "neutralground", "ftlab": "ftlabs"}
_override: TrainingLocation | None = None


def _require(r: Readiness) -> Readiness:
    if not r.ready:
        raise Conflict(r.reason)
    return r


def get_location(kind: str) -> TrainingLocation:
    if kind not in KINDS:
        raise BadRequest(f"the training location must be one of {', '.join(KINDS)}")
    if _override is not None:
        if get_settings().is_production:
            raise Conflict(f"{NOT_SET_UP}: a test stand-in is never used in production")
        return _override
    return _REAL[kind]


def set_location(loc: TrainingLocation | None) -> None:
    """Tests: replace every location. Refused in production, whatever is passed."""
    global _override
    if loc is not None and get_settings().is_production:
        raise RuntimeError("a training location cannot be replaced in production")
    _override = loc


def readiness(db: Session, kind: str, plan: RoundPlan) -> Readiness:
    """`check`, where a feature that is missing or switched off is an ordinary "not set up", never an error."""
    from agora.core import release
    from agora.core.release_gate import FeatureUnavailable

    if _override is None and kind in _MODULES and not release.is_running(_MODULES[kind]):
        return _no("that feature is not switched on here")
    try:
        return get_location(kind).check(db, plan)
    except (ImportError, FeatureUnavailable):
        return _no("that feature is not switched on here")
    except HTTPException as exc:
        return Readiness(False, str(exc.detail))

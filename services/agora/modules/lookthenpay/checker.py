"""The sealed room (`Ground`): it is given the opened file for one check and answers pass/fail per claim ONLY.
No values, rows or samples leave it. The claims are simple and countable on purpose (an AI referee can be fooled).

`FakeGround` (the default in development and tests) runs the same fixed script in this process; the real one is
`sealed.SealedGround`. Production refuses the fake (agora.core.config).
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Protocol

from . import check_job, claims

ASSERTION_KINDS = claims.KINDS


class GroundError(RuntimeError):
    """The check could not run (nothing was decided)."""


class Ground(Protocol):
    def check(self, session_id: str, data: bytes, assertions: list[dict], db: Any = None) -> dict[str, bool]: ...

    def wipe(self, session_id: str) -> dict: ...


class Checker(Protocol):
    def evaluate(self, assertions: list[dict], facts: dict[str, Any]) -> dict[str, bool]: ...


@dataclass
class FakeGround:
    """In-process room. `measured` (tests): sha256 -> facts that replace what the script would have measured."""

    sessions: dict[str, dict] = field(default_factory=dict)
    measured: dict[str, dict] = field(default_factory=dict)
    fail_wipe: bool = False

    def check(self, session_id: str, data: bytes, assertions: list[dict], db: Any = None) -> dict[str, bool]:
        facts = check_job.measure(data, assertions)
        self.sessions[session_id] = {"wiped": False}
        return get_checker().evaluate(assertions, {**facts, **self.measured.get(facts["sha256"], {})})

    def wipe(self, session_id: str) -> dict:
        if self.fail_wipe:
            raise GroundError("wipe failed")
        self.sessions[session_id] = {"wiped": True}
        return {"session_id": session_id, "wiped": True}


class FakeChecker:
    """The fixed script's own comparisons."""

    def evaluate(self, assertions: list[dict], facts: dict[str, Any]) -> dict[str, bool]:
        return check_job.evaluate(assertions, facts)


def _default_ground() -> Ground:
    """AGORA_LTP_GROUND = fake | sealed | auto (default: sealed when AGORA_NEUTRALGROUND_PROVIDER=container)."""
    choice = os.environ.get("AGORA_LTP_GROUND", "auto").strip().lower()
    if choice == "sealed" or (choice == "auto" and os.environ.get("AGORA_NEUTRALGROUND_PROVIDER") == "container"):
        from .sealed import SealedGround

        return SealedGround()
    return FakeGround()


_ground: Ground | None = None
_checker: Checker = FakeChecker()


def get_ground() -> Ground:
    global _ground
    if _ground is None:
        _ground = _default_ground()
    return _ground


def get_checker() -> Checker:
    return _checker


def set_backends(ground: Ground | None = None, checker: Checker | None = None) -> None:
    global _ground, _checker
    _ground = ground or FakeGround()
    _checker = checker or FakeChecker()

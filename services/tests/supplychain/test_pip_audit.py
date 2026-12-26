"""The accepted pip-audit advisories expire, and the reason given for each still holds (scripts/pip_audit.py)."""
from __future__ import annotations

import datetime as dt
import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[3]


def _script(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"supplychain_{name}", ROOT / "scripts" / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


audit = _script("pip_audit")


def test_an_ignore_stops_counting_on_its_expiry_date() -> None:
    entries = audit.parse("CVE-1 2027-01-10 no fix yet\n", dt.date(2027, 1, 1))
    assert [e.advisory for e in audit.in_force(entries, dt.date(2027, 1, 9))] == ["CVE-1"]
    assert audit.in_force(entries, dt.date(2027, 1, 10)) == []
    assert audit.in_force(entries, dt.date(2027, 3, 1)) == []


@pytest.mark.parametrize("line", ["CVE-1 2027-01-10", "CVE-1 soon no fix yet", "CVE-1 2027-06-01 far too long"])
def test_an_ignore_needs_a_date_a_reason_and_a_short_life(line: str) -> None:
    with pytest.raises(ValueError):
        audit.parse(line, dt.date(2027, 1, 1))


def test_the_ignore_file_parses() -> None:
    for line in audit.IGNORES.read_text().splitlines():
        if line and not line.startswith("#"):
            _, expires, _ = line.split(maxsplit=2)
            # Parsed as of its own expiry date: this test must not start failing on a calendar day.
            assert audit.parse(line, dt.date.fromisoformat(expires))


def test_pillow_imagemath_stays_unused() -> None:
    """CVE-2026-137940 is only reachable through PIL.ImageMath, which nothing here may call while it is accepted."""
    if "CVE-2026-137940" not in audit.IGNORES.read_text():
        return
    users = [str(path.relative_to(ROOT)) for folder in ("services/agora", "services/migrations", "scripts", "infra")
             for path in (ROOT / folder).rglob("*.py") if "ImageMath" in path.read_text(errors="ignore")
             and path.name != "pip_audit.py"]
    assert users == []

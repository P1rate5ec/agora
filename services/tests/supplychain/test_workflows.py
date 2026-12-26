"""Workflow hygiene: actions pinned to commits, read-only tokens, time limits, outdated runs cancelled."""
from __future__ import annotations

import re

import pytest

from .test_pip_audit import ROOT

WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))


def _jobs(text: str) -> dict[str, str]:
    """Job name to its block (no YAML parser among the dependencies: jobs are the keys indented two spaces)."""
    body = text.split("\njobs:\n", 1)[1]
    parts = re.split(r"^  ([\w-]+):\n", body, flags=re.MULTILINE)
    return dict(zip(parts[1::2], parts[2::2], strict=True))


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_workflow(path) -> None:
    text = path.read_text()
    for use in re.findall(r"^\s*(?:- )?uses:\s*(\S+)", text, flags=re.MULTILINE):
        assert re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", use), f"{use}: pin to a full commit SHA"
    assert re.search(r"^permissions:\n  contents: read\n", text, flags=re.MULTILINE)
    assert "pull_request_target" not in text
    assert re.search(r"^concurrency:\n", text, flags=re.MULTILINE)
    checkouts = len(re.findall(r"uses: actions/checkout@", text))
    assert text.count("persist-credentials: false") == checkouts
    for name, block in _jobs(text).items():
        assert re.search(r"^    timeout-minutes: \d+", block, flags=re.MULTILINE), f"{name}: no timeout-minutes"
        assert not re.search(r"^      (?!security-events|actions)[\w-]+: write", block, flags=re.MULTILINE), name

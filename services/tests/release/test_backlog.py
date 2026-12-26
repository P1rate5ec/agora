"""Nothing from months ago reaches members when a module is switched on again. For every switchable module: a sample of its
own tests leaves believable data behind, all of it is moved four months back, the worker is told the module was off, and
it is switched on with only the launch core and what it requires (tests/release/timetravel.py). Runs in child pytests,
because the modules' tests use their own fixtures."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

from tests.release.test_off_exhaustive import OFF

SERVICES = Path(__file__).resolve().parents[2]
PER_MODULE = 6
AT_A_TIME = 15  # modules per child: every test builds an app of its own, and a process keeps their memory
# Calls to the chat and feed engines that take something away or repair; everything else would speak to people.
SILENT = {"deactivate_user", "remove_channel_members", "delete_message", "delete_status", "unfollow", "register_bot_key",
          "add_channel_members", "create_bot"}


@pytest.fixture(scope="module")
def journeys(tmp_path_factory) -> dict[str, list[dict]]:
    out = tmp_path_factory.mktemp("timetravel") / "out.jsonl"
    env = {k: v for k, v in os.environ.items() if not k.startswith(("AGORA_FEATURE", "AGORA_RELEASE_", "PYTEST_"))}
    env |= {"AGORA_TIMETRAVEL_ALONE": "after", "AGORA_TIMETRAVEL_STEP": str(PER_MODULE), "AGORA_TIMETRAVEL_OUT": str(out),
            "PYTHONPATH": str(SERVICES)}
    dirs = [f"tests/{m}" for m in OFF if (SERVICES / "tests" / m).is_dir()]
    said = ""
    for i in range(0, len(dirs), AT_A_TIME):
        done = subprocess.run([sys.executable, "-m", "pytest", "-p", "tests.release.timetravel", "-p", "no:cacheprovider",
                               "-q", "--tb=line", *dirs[i:i + AT_A_TIME]], cwd=SERVICES, env=env, capture_output=True,
                              text=True, timeout=1800, check=False)
        said = done.stdout[-3000:] + done.stderr[-3000:]
    assert out.exists(), said
    by: dict[str, list[dict]] = {}
    for line in out.read_text().splitlines():
        d = json.loads(line)
        by.setdefault(d["module"], []).append(d)
    return by


@pytest.mark.parametrize("module", OFF)
def test_switching_on_after_months_tells_nobody_old_news(journeys, module):
    trips = [t for t in journeys.get(module, []) if "failed" not in t]  # a failing test is its own suite's business
    assert trips, f"no test of {module} left data to travel with"
    for t in trips:
        where = t["test"]
        assert "broken" not in t, (where, t.get("broken"))
        assert t["errors"] == [], (where, "jobs that failed on old data")
        assert t["push"] == {} and t["email"] == {}, (where, t["push"], t["email"])
        assert set(t["chat"]) | set(t["social"]) <= SILENT, (where, t["chat"], t["social"])
        assert t["ai"] == {}, (where, "asked the AI about old work")
        per_person = Counter()
        for key, n in t["unread"].items():
            per_person[key.split("|")[0]] += n
        assert max(per_person.values(), default=0) <= 3, (where, t["unread"])

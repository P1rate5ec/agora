#!/usr/bin/env python3
"""The API schema the web tests check their calls against must be the API's real one.

`web/src/lib/__tests__/fixtures/openapi.json` is generated from the code with every module on (also the ones the launch
manifest keeps off), because the web app has screens for all of them.

  services/.venv/bin/python scripts/web_contract.py            compare; exit 1 and name what drifted
  services/.venv/bin/python scripts/web_contract.py --write    regenerate the fixture (`npm run openapi` in web/)

Run by `scripts/ci_local.sh web-contract` (part of the `web` job). Needs the services dependencies; touches no
database, network or service."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "web/src/lib/__tests__/fixtures/openapi.json"
SHOWN = 40


def generate() -> dict[str, Any]:
    for key in [k for k in os.environ if k.startswith("AGORA_")]:
        del os.environ[key]  # the developer's own settings must not change the answer
    # Every module, the money ones too: only their routes are described here, nothing is started or paid.
    os.environ.update({"AGORA_FEATURES_ENABLED": "all", "AGORA_PAYMENTS_ACTIVATED": "1", "AGORA_DEV_AUTH": "1",
                       "AGORA_ENV": "test", "AGORA_DATABASE_URL": "sqlite+pysqlite:///:memory:"})
    sys.path.insert(0, str(ROOT / "services"))
    from agora.main import create_app

    return json.loads(json.dumps(create_app().openapi()))


def text(spec: dict[str, Any]) -> str:
    return json.dumps(spec, indent=1, sort_keys=True) + "\n"


def drift(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    out: list[str] = []
    for label, a, b in (("route", old.get("paths", {}), new.get("paths", {})),
                        ("schema", old.get("components", {}).get("schemas", {}),
                         new.get("components", {}).get("schemas", {}))):
        out += [f"{label} missing from the fixture: {k}" for k in sorted(set(b) - set(a))]
        out += [f"{label} no longer in the API: {k}" for k in sorted(set(a) - set(b))]
        out += [f"{label} changed: {k}" for k in sorted(set(a) & set(b)) if a[k] != b[k]]
    return out or (["other parts of the schema changed"] if old != new else [])


def main() -> int:
    new = generate()
    if "--write" in sys.argv[1:]:
        FIXTURE.write_text(text(new))
        print(f"wrote {FIXTURE.relative_to(ROOT)}: {len(new['paths'])} routes")
        return 0
    problems = drift(json.loads(FIXTURE.read_text()), new)
    if not problems:
        print(f"web contract fixture matches the API: {len(new['paths'])} routes")
        return 0
    for p in problems[:SHOWN]:
        print(p)
    if len(problems) > SHOWN:
        print(f"... and {len(problems) - SHOWN} more")
    print("run `npm run openapi` in web/, then the web tests: they show which calls the change breaks")
    return 1


if __name__ == "__main__":
    sys.exit(main())

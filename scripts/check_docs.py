#!/usr/bin/env python3
"""Docs must not drift from the code (audit Kimi M11).

Checks the public docs against `services/agora/release_manifest.json` and the module folders:
  - docs/RELEASE.md "Launch manifest: `core` = ..." lists exactly the manifest's core modules;
  - every "<N> module folders" / "<N> modules" count in docs/STATUS.md and docs/RELEASE.md that names the backend
    module total equals the number of packages in services/agora/modules;
  - every module folder has a manifest entry and the other way round.
Run: python3 scripts/check_docs.py   (exit 1 and one line per problem on drift). No dependencies.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def core_list_in_release_doc(text: str) -> set[str]:
    m = re.search(r"Launch manifest: `core` = (.*?)\. Everything else is `off`", text, re.S)
    if not m:
        raise SystemExit("docs/RELEASE.md: the 'Launch manifest: `core` = ... Everything else is `off`' sentence is gone")
    names = re.sub(r"\([^)]*\)", "", m.group(1))  # "governance (non-money)" -> "governance"
    return {n.strip() for n in names.replace("\n", " ").split(",") if n.strip()}


def main() -> int:
    manifest = json.loads((ROOT / "services/agora/release_manifest.json").read_text())["modules"]
    folders = {p.name for p in (ROOT / "services/agora/modules").iterdir() if (p / "__init__.py").exists()}
    problems: list[str] = []

    for name in sorted(folders - set(manifest)):
        problems.append(f"module folder '{name}' has no entry in release_manifest.json")
    for name in sorted(set(manifest) - folders):
        problems.append(f"release_manifest.json names '{name}', which is not a module folder")

    core = {n for n, e in manifest.items() if e.get("channel") == "core"}
    documented = core_list_in_release_doc((ROOT / "docs/RELEASE.md").read_text())
    for name in sorted(core - documented):
        problems.append(f"docs/RELEASE.md: core module '{name}' is missing from the launch manifest sentence")
    for name in sorted(documented - core):
        problems.append(f"docs/RELEASE.md: '{name}' is listed as core but the manifest says '{manifest.get(name, {}).get('channel', 'absent')}'")

    count = re.compile(r"(\d+) (?:backend )?module (?:folders|packages)")
    for doc in ("docs/STATUS.md", "docs/RELEASE.md", "docs/ARCHITECTURE.md", "README.md"):
        path = ROOT / doc
        if not path.exists():
            continue
        for n in count.findall(path.read_text()):
            if int(n) != len(folders):
                problems.append(f"{doc}: says {n} module folders, the code has {len(folders)}")

    for p in problems:
        print(p)
    if not problems:
        print(f"docs match the code: {len(folders)} modules, {len(core)} core")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())

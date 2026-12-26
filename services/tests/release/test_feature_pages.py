"""Every feature that ships switched off has a switch-on page (docs/features/<module>.md), and what the pages name
(settings, routes, worker jobs, web screens, log lines, notification kinds) exists in the code."""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

import pytest

from agora.core import release
from agora.core.config import Settings
from agora.jobs import all_jobs

ROOT = Path(__file__).resolve().parents[3]
PAGES = ROOT / "docs" / "features"
MANIFEST = json.loads(release.DEFAULT_MANIFEST.read_text())["modules"]
OFF = sorted(name for name, entry in MANIFEST.items() if entry["channel"] == "off")
HEADINGS = (
    "What members get", "Who can use it", "Settings and keys", "What must be on first", "What starts running",
    "What to watch", "Member questions", "Switching off", "Export and deletion", "Limits",
)
CODE_SPAN = re.compile(r"`([^`\n]+)`")


def _read(*globs: str) -> str:
    return "\n".join(p.read_text(errors="ignore") for g in globs for p in sorted(ROOT.glob(g)) if p.is_file())


@lru_cache
def source() -> str:
    return _read("services/agora/**/*.py", "services/agora/**/*.json", "web/src/lib/**/*.ts",
                 "web/src/components/staff/**/*.tsx", "infra/env/*.example")


@lru_cache
def all_text() -> dict[str, str]:
    return {p.stem: p.read_text() for p in PAGES.glob("*.md")}


def section(text: str, title: str) -> str:
    found = re.search(rf"^## {re.escape(title)}\n(.*?)(?=^## |\Z)", text, re.MULTILINE | re.DOTALL)
    return found.group(1).strip() if found else ""


def test_every_off_module_has_a_page_and_no_page_is_left_over() -> None:
    assert sorted(set(all_text()) - {"README"}) == OFF


@pytest.mark.parametrize("module", OFF)
def test_page_has_every_heading_with_content(module: str) -> None:
    text = all_text()[module]
    assert [h for h in HEADINGS if not section(text, h)] == []
    assert f"Module `{module}`" in text
    assert 3 <= section(text, "Member questions").count("**") / 2 <= 5


def built(name: str, joint: str, code: str) -> bool:
    """A name the code builds from a prefix and a quoted tail, such as f"humanhand.{kind}" with "named"."""
    cuts = [i + 1 for i, c in enumerate(name) if c == joint]
    return any(re.search(rf"""f["']{re.escape(name[:i])}\{{""", code) and f'"{name[i:]}"' in code for i in cuts)


def test_every_setting_named_exists() -> None:
    known = set(re.findall(r"AGORA_[A-Z0-9_]+", source())) | {"AGORA_" + f.upper() for f in Settings.model_fields}
    unknown = []
    for page, text in all_text().items():
        for name in re.findall(r"AGORA_[A-Z0-9_]+(?:<[A-Z]+>|\*)?", text):
            if name.startswith("AGORA_FEATURE_"):
                suffix = name.removeprefix("AGORA_FEATURE_").lower()
                ok = suffix in MANIFEST or name.endswith(("<MODULE>", "_")) or name == "AGORA_FEATURE_COHORT_"
            elif name.endswith("*"):
                ok = any(k.startswith(name[:-1]) for k in known)
            else:
                ok = name in known or built(name, "_", source())
            if not ok:
                unknown.append(f"{page}: {name}")
    assert unknown == []


def test_every_route_named_exists(client) -> None:
    routes: dict[str, set[str]] = {p: {m.upper() for m in ops} for p, ops in client.app.openapi()["paths"].items()}
    patterns = [(re.compile("^" + re.sub(r"\\\{[^}]*\\\}", "[^/]+", re.escape(p)) + "$"), m, p) for p, m in routes.items()]
    missing = []
    for page, text in all_text().items():
        for span in CODE_SPAN.findall(text):
            found = re.fullmatch(r"(?:(GET|POST|PUT|PATCH|DELETE) )?(/v1/\S+)", span)
            if not found:
                continue
            method, path = found.groups()
            if path.endswith("/*"):
                ok = any(p.startswith(path[:-1]) for p in routes)
            else:
                ok = any((pat.match(path) or p == path) and (not method or method in m) for pat, m, p in patterns)
            if not ok:
                missing.append(f"{page}: {span}")
    assert missing == []


def test_every_job_named_exists() -> None:
    jobs = {j.name for j in all_jobs() if j.available}
    missing = []
    for page, text in all_text().items():
        named = re.findall(r"`job ([a-z_]+\.[a-z_]+)(?: ok| failed)?`", text)
        for title in ("What starts running", "Switching off"):
            named += [s for s in CODE_SPAN.findall(section(text, title)) if re.fullmatch(r"[a-z]+\.[a-z_]+", s)
                      and s.split(".")[0] in {*MANIFEST, "verdict"}
                      and not re.search(rf"[\"']{re.escape(s)}[\"']", source())]
        missing += [f"{page}: {n}" for n in named if n not in jobs]
        if page in MANIFEST:
            own = [j.name for j in all_jobs() if j.available and release.job_module(j) == page]
            missing += [f"{page}: job {n} is not listed" for n in own
                        if f"`{n}`" not in section(text, "What starts running")]
    assert missing == []


def test_every_web_screen_named_exists() -> None:
    app = ROOT / "web" / "src" / "app"
    screens = set()
    for page in app.rglob("page.tsx"):
        parts = [p for p in page.parent.relative_to(app).parts if not p.startswith("(")]
        screens.add("/" + "/".join(parts))
    missing = []
    for name, text in all_text().items():
        line = next((ln for ln in text.splitlines() if ln.startswith("Module `")), "")
        for span in CODE_SPAN.findall(line.split("Web screens:", 1)[-1] if "Web screens:" in line else ""):
            path = re.sub(r"\{[^}]+\}", "[id]", span)
            if path not in screens and not (path.startswith("/desk/") and "/desk/[slug]" in screens):
                missing.append(f"{name}: {span}")
    assert missing == []


def test_every_log_line_and_kind_to_watch_exists_in_the_code() -> None:
    text_of_code = source()
    missing = []
    for page, text in all_text().items():
        for span in CODE_SPAN.findall(section(text, "What to watch")):
            if span.startswith(("job ", "/", "AGORA_", "python ", "GET ", "POST ")):
                continue
            if span.endswith(".*"):
                ok = span[:-1] in text_of_code
            else:
                ok = span in text_of_code or built(span, ".", text_of_code)
            if not ok:
                missing.append(f"{page}: {span}")
    assert missing == []

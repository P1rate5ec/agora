"""The status documents must agree with the release manifest and the module folders (Kimi M11)."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
MANIFEST = ROOT / "services/agora/release_manifest.json"
MODULES = ROOT / "services/agora/modules"


def _manifest_core() -> set[str]:
    mods = json.loads(MANIFEST.read_text())["modules"]
    return {n for n, e in mods.items() if e["channel"] == "core"}


def test_release_md_core_list_matches_manifest():
    text = (ROOT / "docs/RELEASE.md").read_text()
    m = re.search(r"Launch manifest: `core` = (.*?)\.\s*\n?(?:\n|Everything)", text, re.DOTALL)
    assert m, "RELEASE.md lost its 'Launch manifest: `core` = ...' sentence"
    names = {re.sub(r"\s*\(.*?\)", "", n).strip() for n in re.split(r",", re.sub(r"\s+", " ", m.group(1)))}
    names.discard("")
    assert names == _manifest_core()


def test_status_md_module_count_matches_folders():
    folders = [p for p in MODULES.iterdir() if (p / "__init__.py").exists()]
    m = re.search(r"(\d+) module folders", (ROOT / "docs/STATUS.md").read_text())
    assert m, "STATUS.md no longer states the module count"
    assert int(m.group(1)) == len(folders)


def test_promoted_core_modules_have_a_promotion_record():
    text = (ROOT / "docs/RELEASE.md").read_text()
    for name in ("questions", "reputation", "avatars"):
        row = re.search(rf"^\| {name} \|.*$", text, re.MULTILINE)
        assert row and "the founder" in row.group(0) and "alpha gate" in row.group(0)

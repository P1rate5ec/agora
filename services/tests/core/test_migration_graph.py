"""Branches add migrations in parallel, so a merge can leave two files with one revision id (Alembic keeps only one of
them and says so in a warning) or two heads (`alembic upgrade head` then refuses to run). This reads the files as
text: milliseconds, no database, and it names the files to fix."""
from __future__ import annotations

import ast
from collections import defaultdict
from pathlib import Path

VERSIONS = Path(__file__).resolve().parents[2] / "migrations" / "versions"


def read_graph(folder: Path) -> dict[str, tuple[str, tuple[str, ...]]]:
    """file name -> (revision, the revisions it follows)."""
    out: dict[str, tuple[str, tuple[str, ...]]] = {}
    for path in sorted(folder.glob("*.py")):
        found: dict[str, object] = {}
        for node in ast.parse(path.read_text(encoding="utf-8")).body:
            targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []
            for t in targets:
                if isinstance(t, ast.Name) and t.id in ("revision", "down_revision") and node.value is not None:
                    found[t.id] = ast.literal_eval(node.value)
        down = found.get("down_revision")
        parents = () if down is None else (down,) if isinstance(down, str) else tuple(down)  # type: ignore[arg-type]
        out[path.name] = (str(found.get("revision") or ""), parents)
    return out


def graph_problems(graph: dict[str, tuple[str, tuple[str, ...]]]) -> list[str]:
    files: dict[str, list[str]] = defaultdict(list)
    for name, (revision, _) in graph.items():
        files[revision].append(name)
    problems = [f"revision id {rev or '(none)'} is used by {', '.join(names)}: give each file its own id"
                for rev, names in sorted(files.items()) if len(names) > 1 or not rev]
    followed = {p for _, parents in graph.values() for p in parents}
    problems += [f"{name} follows {p}, which no file defines"
                 for name, (_, parents) in graph.items() for p in parents if p not in files]
    heads = sorted(set(files) - followed)
    if len(heads) != 1:
        problems.append("there must be exactly one head, found: " + ", ".join(f"{h} ({files[h][0]})" for h in heads))
    bases = [name for name, (_, parents) in graph.items() if not parents]
    if len(bases) != 1:
        problems.append("there must be exactly one first migration, found: " + ", ".join(bases))
    return problems


def test_one_head_and_unique_revision_ids():
    graph = read_graph(VERSIONS)
    assert len(graph) > 100  # the folder was found and read
    assert graph_problems(graph) == []


def test_the_guard_sees_each_fault():
    good = {"a.py": ("a", ()), "b.py": ("b", ("a",)), "c.py": ("c", ("a",)), "m.py": ("m", ("b", "c"))}
    assert graph_problems(good) == []
    assert any("a.py" in p and "b2.py" in p for p in graph_problems(
        {"a.py": ("a", ()), "b2.py": ("a", ())}))
    two_heads = {k: v for k, v in good.items() if k != "m.py"}
    assert [p for p in graph_problems(two_heads) if "exactly one head" in p and "b.py" in p and "c.py" in p]
    assert [p for p in graph_problems({**good, "x.py": ("x", ("gone",))}) if "no file defines" in p]

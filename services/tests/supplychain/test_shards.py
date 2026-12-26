"""The CI matrix runs every backend test folder exactly once (scripts/test_shards.py)."""
from __future__ import annotations

import pytest

from .test_pip_audit import ROOT, _script

shards = _script("test_shards")
FOLDERS = sorted(p.name for p in (ROOT / "services" / "tests").iterdir() if p.is_dir() and p.name not in ("pg", "__pycache__"))


@pytest.mark.parametrize("total", [1, 3, 4])
def test_every_folder_is_in_exactly_one_shard(total: int) -> None:
    weights = shards.load_weights()
    seen = [name for i in range(1, total + 1) for name in shards.shard(FOLDERS, i, total, weights)]
    assert sorted(seen) == FOLDERS


def test_shards_are_about_even() -> None:
    weights = shards.load_weights()
    loads = [sum(weights.get(f, shards.DEFAULT_WEIGHT) for f in shards.shard(FOLDERS, i, 4, weights)) for i in (1, 2, 3, 4)]
    assert max(loads) - min(loads) <= max(weights.values())


@pytest.mark.parametrize("bad", [(0, 4), (5, 4)])
def test_a_shard_outside_the_range_is_refused(bad: tuple[int, int]) -> None:
    with pytest.raises(ValueError):
        shards.shard(FOLDERS, *bad, {})

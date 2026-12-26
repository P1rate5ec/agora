#!/usr/bin/env python3
"""Split the backend test folders into even shards: `test_shards.py <i>/<n> <folder>...` prints shard i's folders,
slowest first (scripts/ci_local.sh, CI_SHARD). Weights: scripts/test_weights.txt. Standard library only."""
from __future__ import annotations

import sys
from pathlib import Path

WEIGHTS = Path(__file__).with_name("test_weights.txt")
DEFAULT_WEIGHT = 30


def load_weights(path: Path = WEIGHTS) -> dict[str, int]:
    rows = (line.split() for line in path.read_text().splitlines() if line.strip() and not line.startswith("#"))
    return {name: int(seconds) for name, seconds in rows}


def shard(folders: list[str], index: int, total: int, weights: dict[str, int]) -> list[str]:
    """Heaviest folder first into the lightest shard: every folder lands in exactly one shard."""
    if not 1 <= index <= total:
        raise ValueError(f"shard {index}/{total}: the index runs from 1 to the number of shards")
    loads = [0] * total
    bins: list[list[str]] = [[] for _ in range(total)]
    for name in sorted(set(folders), key=lambda f: (-weights.get(f, DEFAULT_WEIGHT), f)):
        lightest = loads.index(min(loads))
        bins[lightest].append(name)
        loads[lightest] += weights.get(name, DEFAULT_WEIGHT)
    return bins[index - 1]


def main(argv: list[str]) -> int:
    try:
        index, total = (int(part) for part in argv[0].split("/"))
        names = shard(argv[1:], index, total, load_weights())
    except (IndexError, ValueError) as error:
        print(f"test_shards: {error}; usage: test_shards.py <i>/<n> <folder>...", file=sys.stderr)
        return 2
    print("\n".join(names))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

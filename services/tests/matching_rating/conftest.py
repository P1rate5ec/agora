import sys
from datetime import date
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[3] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from matching_rating import analyze, build, profiles, sample

TODAY, DELETE_BY = date(2027, 1, 1), date(2027, 3, 31)


def make_kit(folder: Path, community: dict, seed: int = 11) -> dict:
    build.build(profiles.parse(community), folder, DELETE_BY, "the organiser", seed=seed, today=TODAY)
    return analyze.load_key(folder)


@pytest.fixture(scope="session")
def community() -> dict:
    return sample.build(seed=3)


@pytest.fixture(scope="session")
def kit_dir(tmp_path_factory: pytest.TempPathFactory, community: dict) -> Path:
    from agora.main import load_modules

    load_modules()
    folder = tmp_path_factory.mktemp("kit")
    make_kit(folder, community)
    return folder


@pytest.fixture(scope="session")
def key(kit_dir: Path) -> dict:
    return analyze.load_key(kit_dir)

"""Production refuses to start while a running module lacks its own key; modules that are off need none."""
from __future__ import annotations

import base64
import os

import pytest
from cryptography.fernet import Fernet

from agora.core import modulekeys, release

EAR, SKILL = "AGORA_OUTSIDEEAR_KEY", "AGORA_SKILL_SIGNING_KEY"


@pytest.fixture
def running(monkeypatch):
    on: set[str] = set()
    monkeypatch.setattr(release, "is_running", lambda name: name in on)
    for n in (EAR, SKILL):
        monkeypatch.delenv(n, raising=False)
    return on


def test_only_running_modules_are_checked(running):
    assert modulekeys.problems() == []
    running.update({"outsideear", "signedskills"})
    assert [p.split()[0] for p in modulekeys.problems()] == [EAR, SKILL]
    assert modulekeys.problems({"payments"}) == []  # a split worker that runs none of their jobs
    assert [p.split()[0] for p in modulekeys.problems({"outsideear", None})] == [EAR]


@pytest.mark.parametrize("value", ["", ",", "short", "k" * 20, base64.b64encode(os.urandom(16)).decode()])
def test_a_malformed_key_is_refused_and_never_shown(value, running, monkeypatch):
    running.update({"outsideear", "signedskills"})
    monkeypatch.setenv(EAR, value)
    monkeypatch.setenv(SKILL, value)
    out = modulekeys.problems()
    assert len(out) == 2 and not (len(value) > 1 and value in " ".join(out))


def test_valid_keys_pass(running, monkeypatch):
    running.update({"outsideear", "signedskills"})
    new, old = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    monkeypatch.setenv(SKILL, base64.b64encode(os.urandom(32)).decode())
    for value in (new, f"{new}, {old}"):  # two while a key is being replaced
        monkeypatch.setenv(EAR, value)
        assert modulekeys.problems() == []
    monkeypatch.setenv(EAR, f"{new},broken")
    assert [p.split()[0] for p in modulekeys.problems()] == [EAR]


@pytest.fixture
def production(running, monkeypatch):
    """Production with every other start check satisfied (they have tests of their own)."""
    from types import SimpleNamespace

    from agora import main, worker

    settings = SimpleNamespace(is_production=True, problems=list)
    monkeypatch.setattr(main, "get_settings", lambda: settings)
    monkeypatch.setattr("agora.core.config.get_settings", lambda: settings)  # worker.main
    monkeypatch.setattr(worker, "start_problems", lambda *a, **k: [])
    monkeypatch.setattr("agora.core.auth.dev_auth_problems", lambda s: [])
    monkeypatch.setattr(release, "problems", list)
    return running


def test_api_and_worker_refuse_to_start_without_the_key(production, monkeypatch):
    from agora import main, worker

    class Started(Exception):
        pass

    def started():
        raise Started

    monkeypatch.setattr("agora.core.db.init_db", started)  # the first step after the checks
    production.add("outsideear")
    with pytest.raises(RuntimeError, match=EAR):
        main.create_app()
    with pytest.raises(SystemExit, match=EAR):
        worker.main(["--once"])
    with pytest.raises(Started):  # a split worker does not hold the key and does not need it
        worker.main(["--once", "--only", "payments.*"])

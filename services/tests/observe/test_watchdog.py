"""The small server's watchdog: what counts as broken, one message per change, no flood, nothing lost."""
from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3] / "infra" / "deploy" / "small-server"


def _load(name: str):
    sys.path.insert(0, str(ROOT))
    spec = importlib.util.spec_from_file_location(name, ROOT / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


checks = _load("watchdog_checks")
watchdog = _load("watchdog")

DOWN = {"chat": (False, "HTTP 502")}
UP = {"chat": (True, "answers")}


@pytest.fixture
def sent(monkeypatch):
    out: list[tuple[str, str]] = []
    monkeypatch.setattr(watchdog, "notify", lambda env, s, t: out.append((s, t)) or True)
    return out


def _run(tmp_path, results, at):
    return watchdog.step({"DOMAIN": "agora.test"}, results, tmp_path / "s.json", now=at)


def test_one_message_per_change(tmp_path, sent):
    _run(tmp_path, DOWN, 1000)
    assert sent == []  # one failed look is not a problem yet
    for t in (1120, 1240, 1360):
        _run(tmp_path, DOWN, t)
    assert [s for s, _ in sent] == ["Agora: 1 problem"]
    _run(tmp_path, UP, 1480)
    _run(tmp_path, UP, 1600)
    _run(tmp_path, UP, 1720)
    assert [s for s, _ in sent] == ["Agora: 1 problem", "Agora: recovered"]
    assert "was broken for 10 min" in sent[1][1]


def test_a_blip_is_silent_and_a_long_problem_is_repeated_daily(tmp_path, sent):
    _run(tmp_path, DOWN, 1000)
    _run(tmp_path, UP, 1120)
    _run(tmp_path, DOWN, 1240)
    assert sent == []
    _run(tmp_path, DOWN, 1360)
    _run(tmp_path, DOWN, 1360 + watchdog.REMIND_S + 1)
    assert len(sent) == 2 and "STILL" in sent[1][1]


def test_an_unsent_message_is_tried_again(tmp_path, monkeypatch):
    monkeypatch.setattr(watchdog, "notify", lambda *a: False)
    _run(tmp_path, DOWN, 1000)
    assert _run(tmp_path, DOWN, 1120)
    got: list[str] = []
    monkeypatch.setattr(watchdog, "notify", lambda env, s, t: got.append(s) or True)
    _run(tmp_path, DOWN, 1240)
    assert got == ["Agora: 1 problem"]


def test_never_more_than_the_hourly_cap(tmp_path, sent):
    t = 1000.0
    for _ in range(20):
        for results in (DOWN, DOWN, UP, UP):
            t += 30
            _run(tmp_path, results, t)
    assert len(sent) == watchdog.MAX_PER_HOUR


def test_channels_skip_the_mail_catcher():
    env = {"WATCH_EMAIL": "o@example.org", "SMTP_HOST": "mailpit"}
    assert watchdog.channels(env) == []
    both = {**env, "SMTP_HOST": "smtp.example.org", "WATCH_WEBHOOK_URL": "https://ntfy.example.org/x"}
    assert [n for n, _ in watchdog.channels(both)] == ["e-mail", "webhook"]


def test_database_checks():
    good = "worker|40\njobs|\ndead|0\nconnections|12/60\n"
    out = checks.database_checks(lambda q: good)
    assert all(ok for ok, _ in out.values()) and len(out) == 5
    bad = checks.database_checks(lambda q: "worker|4000\njobs|support.purge\ndead|2\nconnections|55/60\n")
    assert [k for k, (ok, _) in bad.items() if not ok] == [
        "database connections", "background worker", "scheduled jobs", "stuck deliveries"]

    def boom(q):
        raise RuntimeError("no")

    assert checks.database_checks(boom)["database"][0] is False


def test_the_query_names_real_tables_and_columns():
    from agora.core.db import Base

    for table, columns in {"core_job_runs": ("last_started_at", "last_status", "name"),
                           "event_outbox": ("status",), "core_side_effects": ("status",)}.items():
        assert table in checks.SQL
        assert set(columns) <= set(Base.metadata.tables[table].columns.keys())


def test_containers():
    out = checks.container_checks("api running healthy\nzulip running unhealthy\nworker exited \nmigrate exited \n")
    assert out["containers"] == (False, "worker exited, zulip unhealthy")
    assert checks.container_checks("")["containers"][0] is False
    assert checks.container_checks("api running healthy\n")["containers"][0] is True


def test_memory_and_swap(tmp_path):
    info = tmp_path / "meminfo"
    info.write_text("MemTotal: 8000000 kB\nMemAvailable: 400000 kB\nSwapTotal: 1000 kB\nSwapFree: 300 kB\n")
    out = checks.resource_checks((str(tmp_path),), str(info))
    assert not out["memory"][0] and not out["swap"][0] and "disk" in out


def test_web_checks_against_a_local_stand_in():
    import http.server
    import threading

    class Stub(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = {"/readyz": b'{"ready":true}', "/signin": b"<html>", "/health": b"OK"}.get(self.path)
            self.send_response(200 if body else 502)
            self.end_headers()
            self.wfile.write(body or b"")

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Stub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        env = {"DOMAIN": "agora.invalid", "AGORA_INGRESS": "tunnel", "AGORA_TUNNEL_PORT": str(server.server_port)}
        out = checks.web_checks(env)
    finally:
        server.shutdown()
    assert out["api"][0] and out["website"][0] and out["feed"][0]
    assert out["chat"] == (False, "HTTP 502") and out["sign-in"] == (False, "HTTP 502")
    assert out["certificate and tunnel"][0] is False  # the public name does not exist


@pytest.fixture
def pings(monkeypatch):
    out: list[int] = []
    monkeypatch.setattr(watchdog, "ping", lambda env: out.append(1))
    return out


def test_the_ping_stops_only_for_a_problem_nobody_was_told_about(tmp_path, pings):
    _run(tmp_path, UP, 1000)  # no channel at all: only a watch service listens
    _run(tmp_path, DOWN, 1120)
    assert len(pings) == 2
    _run(tmp_path, DOWN, 1240)
    _run(tmp_path, DOWN, 1360)
    assert len(pings) == 2
    _run(tmp_path, UP, 1480)
    assert len(pings) == 3


def test_the_ping_goes_on_when_the_message_went_out(tmp_path, sent, pings):
    for t in (1000, 1120, 1240):
        _run(tmp_path, DOWN, t)
    assert len(sent) == 1 and len(pings) == 3


def test_quiet_while_an_update_runs_but_not_for_ever(tmp_path):
    f = tmp_path / "s.json"
    _run(tmp_path, DOWN, 1000)
    assert not watchdog.busy(f, 1100, False)
    assert watchdog.busy(f, 1200, True) and watchdog.busy(f, 1200 + 3600, True)
    assert not watchdog.busy(f, 1200 + watchdog.BUSY_S + 1, True)
    assert not watchdog.busy(f, 9000, False) and watchdog.busy(f, 9100, True)
    assert watchdog.load_state(f)["checks"]["chat"]["bad"] == 1  # what it knew is kept


@pytest.mark.skipif(not shutil.which("flock"), reason="Linux only, like the server")
def test_a_running_update_and_one_cut_off(tmp_path):
    lock, step = tmp_path / "lock", tmp_path / "last" / "step"
    assert not checks.update_running(tmp_path) and checks.update_check(tmp_path) == {}
    lock.touch()
    step.parent.mkdir()
    step.write_text("started\n")
    with lock.open("w") as held:
        # As update.sh does it: a command that ends takes the lock on a file the script keeps open.
        subprocess.run(["flock", "-n", str(held.fileno())], pass_fds=[held.fileno()], check=True)
        assert checks.update_running(tmp_path) and checks.update_check(tmp_path)["update"][0] is True
    assert not checks.update_running(tmp_path)
    assert checks.update_check(tmp_path)["update"][0] is False
    step.write_text("done\n")
    assert checks.update_check(tmp_path)["update"][0] is True


def test_disk_is_counted_like_df(tmp_path, monkeypatch):
    # 100 GB, 40 used, 5 of them reserved for root, 45 free for others: 47% (df rounds up)
    from types import SimpleNamespace

    monkeypatch.setattr(checks.shutil, "disk_usage", lambda p: SimpleNamespace(total=100, used=40, free=45))
    assert checks.resource_checks((str(tmp_path),), str(tmp_path / "none"))["disk"] == (True, "47% full")

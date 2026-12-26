#!/usr/bin/env python3
"""Agora's watchdog: tells the owner within minutes when something breaks, and when it works again.

    sudo infra/deploy/small-server/watchdog.py setup   run every 2 minutes (systemd timer, or cron)
    sudo infra/deploy/small-server/watchdog.py test    send a test message now
         infra/deploy/small-server/watchdog.py status  look once and print; sends nothing
    watchdog.py outside URL [URL ...]                  from ANOTHER machine: are the public addresses up? (cron)

Where messages go, in infra/.env (outside mode: the environment, or --env-file):
    WATCH_EMAIL=you@...       through the SMTP_* relay Agora already uses
    WATCH_WEBHOOK_URL=https://...   a plain-text POST (ntfy-style: the Title header holds the subject)
    WATCH_PING_URL=https://...      opened after every run, except while there is a problem you could not be told about; a
                                    "dead man's switch" service alerts when that stops. Works alone, too: then silence
                                    means any problem

One message per change of state. A check must fail twice in a row before it is reported (about 4 minutes) and pass
twice before "recovered". A problem that lasts is repeated once a day. Never more than 6 messages an hour. A message
that could not be sent is tried again on the next run. Messages hold check names and numbers only. While update.sh or
feature.sh runs, which stop services on purpose, nothing is looked at (for two hours at most)."""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import sys
import tempfile
import time
import urllib.request
from collections.abc import Callable
from email.message import EmailMessage
from pathlib import Path

HERE = Path(__file__).resolve().parent
INFRA = HERE.parent.parent
sys.path.insert(0, str(HERE))

import watchdog_checks as checks

STATE_DIR = Path(os.environ.get("AGORA_WATCH_STATE_DIR", "/var/lib/agora-watch"))
FAILS_BEFORE_ALERT = 2
PASSES_BEFORE_RECOVERY = 2
REMIND_S = 24 * 3600
MAX_PER_HOUR = 6
BUSY_S = 2 * 3600


def read_env(path: Path) -> dict[str, str]:
    try:
        lines = path.read_text().splitlines()
    except OSError:
        return {}
    pairs = (line.split("=", 1) for line in lines if "=" in line and not line.lstrip().startswith("#"))
    return {k.strip(): v.strip().strip("'\"") for k, v in pairs}


def _minutes(seconds: float) -> str:
    m = int(seconds // 60)
    return f"{m} min" if m < 120 else f"{m // 60} h"


def decide(state: dict, results: checks.Result, now: float) -> tuple[dict, list[str], str]:
    """(state after this run, message lines, subject). The returned state assumes the message is delivered; when it is
    not, the caller keeps `pending(old, new)` instead."""
    new: dict = {"checks": {}, "busy_since": state.get("busy_since"), "sent": [t for t in state.get("sent", []) if now - t < 3600]}
    lines: list[str] = []
    problems = recovered = 0
    for name, (ok, detail) in results.items():
        c = dict(state.get("checks", {}).get(name) or {"bad": 0, "good": 0, "alerting": False, "since": now, "told": 0})
        if ok:
            c["good"], c["bad"] = c["good"] + 1, 0
            if c["alerting"] and c["good"] >= PASSES_BEFORE_RECOVERY:
                lines.append(f"RECOVERED  {name}: {detail} (was broken for {_minutes(now - c['since'])})")
                c["alerting"] = False
                recovered += 1
        else:
            if c["bad"] == 0 and not c["alerting"]:
                c["since"] = now
            c["bad"], c["good"] = c["bad"] + 1, 0
            if not c["alerting"] and c["bad"] >= FAILS_BEFORE_ALERT:
                lines.append(f"PROBLEM    {name}: {detail}")
                c["alerting"], c["told"] = True, now
                problems += 1
            elif c["alerting"] and now - c["told"] >= REMIND_S:
                lines.append(f"STILL      {name}: {detail} (since {_minutes(now - c['since'])})")
                c["told"] = now
                problems += 1
        new["checks"][name] = c
    for name, c in state.get("checks", {}).items():
        new["checks"].setdefault(name, c)  # a check that could not run keeps its history
    subject = (f"Agora: {problems} problem{'s' if problems != 1 else ''}" if problems else
               "Agora: recovered") + (f", {recovered} recovered" if problems and recovered else "")
    return new, lines, subject


def held(old: dict, new: dict) -> dict:
    """The message did not go out: keep the counts, but not the "told" marks, so the next run says it again."""
    for name, c in new["checks"].items():
        before = old.get("checks", {}).get(name, {})
        c["alerting"], c["told"] = before.get("alerting", False), before.get("told", 0)
    return new


def _smtp_module():
    """Agora's own TLS-only mail sender (services/agora/smtp.py, standard library), loaded without the package."""
    spec = importlib.util.spec_from_file_location("agora_watch_smtp", INFRA.parent / "services" / "agora" / "smtp.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def send_mail(env: dict[str, str], subject: str, text: str) -> None:
    smtp = _smtp_module()
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = env.get("SMTP_FROM") or env["WATCH_EMAIL"], env["WATCH_EMAIL"], subject
    msg.set_content(text)
    smtp.Relay(env["SMTP_HOST"], int(env.get("SMTP_PORT") or 587), env.get("SMTP_USER", ""),
               env.get("SMTP_PASSWORD", "")).send(msg, env["WATCH_EMAIL"])


def send_webhook(url: str, subject: str, text: str) -> None:
    request = urllib.request.Request(url, data=text.encode(), method="POST",
                                     headers={"Title": subject, "Content-Type": "text/plain; charset=utf-8",
                                              "User-Agent": "agora-watchdog"})
    with urllib.request.urlopen(request, timeout=20):
        pass


def channels(env: dict[str, str]) -> list[tuple[str, Callable[[str, str], None]]]:
    out: list[tuple[str, Callable[[str, str], None]]] = []
    # The on-server mail catcher keeps mail on the server: it would look sent and never arrive.
    if env.get("WATCH_EMAIL") and env.get("SMTP_HOST") and env["SMTP_HOST"] != "mailpit":
        out.append(("e-mail", lambda s, t: send_mail(env, s, t)))
    if env.get("WATCH_WEBHOOK_URL", "").startswith(("https://", "http://")):
        out.append(("webhook", lambda s, t: send_webhook(env["WATCH_WEBHOOK_URL"], s, t)))
    return out


def notify(env: dict[str, str], subject: str, text: str) -> bool:
    """True when at least one channel took it."""
    took = False
    for name, send in channels(env):
        try:
            send(subject, text)
            took = True
        except Exception as exc:  # noqa: BLE001 - the other channel may work; the class only, never the reply text
            print(f"{name} failed: {type(exc).__name__}", file=sys.stderr)
    return took


def load_state(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def save_state(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".state.")
    with os.fdopen(fd, "w") as f:
        json.dump(state, f)
    os.replace(tmp, path)


def step(env: dict[str, str], results: checks.Result, state_file: Path, now: float | None = None) -> list[str]:
    """One run: decide, send, remember. Returns the message lines (sent or not)."""
    now = now or time.time()
    old = load_state(state_file)
    new, lines, subject = decide(old, results, now)
    if lines:
        where = env.get("DOMAIN", "")
        text = "\n".join(lines) + f"\n\n{where}\nOn the server: infra/deploy/small-server/health.sh\n"
        if len(new["sent"]) < MAX_PER_HOUR and notify(env, subject, text):
            new["sent"].append(now)
        else:
            new = held(old, new)
            print("message not sent; it is tried again on the next run", file=sys.stderr)
    save_state(state_file, new)
    if not any(c["bad"] >= FAILS_BEFORE_ALERT and not c["alerting"] for c in new["checks"].values()):
        ping(env)
    return lines


def busy(state_file: Path, now: float, held_now: bool) -> bool:
    """An update or a switch is at work and has been for less than BUSY_S: not the moment to judge the services."""
    state = load_state(state_file)
    since = (state.get("busy_since") or now) if held_now else None
    if since != state.get("busy_since"):
        save_state(state_file, {**state, "busy_since": since})
    return since is not None and now - since < BUSY_S


def ping(env: dict[str, str]) -> None:
    url = env.get("WATCH_PING_URL", "")
    if url.startswith(("https://", "http://")):
        try:
            urllib.request.urlopen(url, timeout=10).close()
        except Exception as exc:  # noqa: BLE001
            print(f"ping failed: {type(exc).__name__}", file=sys.stderr)


def setup(env: dict[str, str]) -> int:
    if os.geteuid() != 0:
        print("run it with sudo", file=sys.stderr)
        return 1
    ways = [n for n, _ in channels(env)] + (["the watch service"] if env.get("WATCH_PING_URL") else [])
    if not ways:
        print("Nothing would reach you: set WATCH_EMAIL (with a real SMTP relay), WATCH_WEBHOOK_URL or WATCH_PING_URL in "
              "infra/.env, then run this again.", file=sys.stderr)
        return 1
    root = Path(os.environ.get("AGORA_SYSTEM_ROOT") or "/")
    units = root / "etc/systemd/system"
    if shutil.which("systemctl") and (root / "run/systemd/system").is_dir():
        units.mkdir(parents=True, exist_ok=True)
        for name in ("agora-watchdog.service", "agora-watchdog.timer"):
            (units / name).write_text((HERE / "systemd" / name).read_text().replace("@INFRA@", str(INFRA)))
        for command in (["systemctl", "daemon-reload"], ["systemctl", "enable", "--now", "agora-watchdog.timer"]):
            if checks.run(command).returncode:
                print(f"failed: {' '.join(command)}", file=sys.stderr)
                return 1
    elif (root / "etc/cron.d").is_dir():
        (root / "etc/cron.d/agora-watchdog").write_text(f"*/2 * * * * root {HERE}/watchdog.py run >/dev/null\n")
    else:
        print(f"no systemd and no cron: run '{HERE}/watchdog.py run' every 2 minutes", file=sys.stderr)
        return 1
    print(f"the watchdog runs every 2 minutes; messages go by {' and '.join(ways)}")
    return 0


def main(argv: list[str]) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Agora watchdog")
    parser.add_argument("command", choices=("run", "status", "test", "setup", "outside"))
    parser.add_argument("urls", nargs="*", help="outside: https addresses to check")
    parser.add_argument("--env-file", type=Path, default=None)
    args = parser.parse_args(argv)
    env = {**read_env(args.env_file or INFRA / ".env"), **{k: v for k, v in os.environ.items()
                                                          if k.startswith(("WATCH_", "SMTP_"))}}
    if args.command == "setup":
        return setup(env)
    if args.command == "test":
        sent = notify(env, "Agora: test message", "The watchdog can reach you.\n")
        print("sent" if sent else "NOT sent: see the settings in this file's first lines")
        return 0 if sent else 1
    if args.command == "outside":
        if not args.urls:
            parser.error("outside needs at least one https address")
        state = Path(os.environ.get("AGORA_WATCH_STATE_DIR") or Path.home() / ".agora-watch") / "outside.json"
        results = {url.split("://")[-1].split("/")[0]: checks.public_check(url) for url in args.urls}
        step(env, results, state)
    else:
        if args.command == "run" and busy(STATE_DIR / "state.json", time.time(), checks.update_running()):
            print("an update or a switch is running; not looking now")
            ping(env)
            return 0
        results = checks.server_checks(HERE, env)
        if args.command == "run":
            step(env, results, STATE_DIR / "state.json")
    for name, (ok, detail) in results.items():
        print(f"{'ok  ' if ok else 'FAIL'}  {name}: {detail}")
    return 0 if all(ok for ok, _ in results.values()) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

"""Switch one feature on or off, safely (docs/RELEASE.md, "One feature a week"):

    python -m agora.ops.feature list                              every switchable module and what it still needs
    python -m agora.ops.feature preflight <module> --channel labs read-only: READY, or what blocks
    python -m agora.ops.feature plan <module> --channel labs      the settings to change on the server
    python -m agora.ops.feature rollback <module>                 how to take it back, and what that switches off
    python -m agora.ops.feature settings <module>                 fingerprints of its settings (api and worker must agree)
    python -m agora.ops.feature needs <module>                    for scripts: "channel", "switch" and "key" lines

Run it inside the api container (`dc exec api ...`; infra/deploy/small-server/feature.sh does), so that it sees the
settings and the database the service uses. It writes nothing: the transaction is read-only on Postgres and rolled back.
Exit status: 0 ready, 1 blocked, 2 wrong use. No secret is printed."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from typing import Any

from agora.core import modulekeys, release
from agora.core.config import get_settings, selected_fakes

from . import feature_facts as facts
from . import feature_state

CHANNELS = ("labs", "alpha", "beta", "ga")
WIDTH = {"off": 0, "labs": 1, "alpha": 2, "beta": 3, "ga": 4, "core": 5}
FILES = "infra/env/api.env and infra/env/worker.env (both)"


@dataclass
class Report:
    module: str
    channel: str
    blocks: list[str] = field(default_factory=list)  # must be solved first
    warnings: list[str] = field(default_factory=list)  # works, but know this
    effects: list[str] = field(default_factory=list)  # what starts or goes out the moment it is on

    @property
    def ready(self) -> bool:
        return not self.blocks


@contextmanager
def pretend(module: str, channel: str) -> Iterator[None]:
    """The release registry as it would be with this one module on `channel` (this process only)."""
    key = f"AGORA_FEATURE_{module.upper()}"
    before = os.environ.get(key)
    os.environ[key] = channel
    try:
        yield
    finally:
        if before is None:
            del os.environ[key]
        else:
            os.environ[key] = before


def _start_problems() -> set[str]:
    """Everything that would stop the API or the worker from starting in production."""
    s = get_settings().model_copy(update={"env": "production"})
    return {*s.problems(), *release.problems(), *modulekeys.problems()}


def is_set(name: str) -> bool:
    return os.environ.get(name, "").strip() not in ("", "CHANGE_ME")


def _requires(rep: Report, entry: dict[str, Any]) -> None:
    st = release.state()
    for r in entry.get("requires", ()):
        have = st.channel(r)
        if WIDTH[have] < WIDTH[rep.channel]:
            rep.blocks.append(f"needs {r} on {rep.channel} or wider first (it is {have})")


def _switches(rep: Report, entry: dict[str, Any]) -> None:
    main = entry.get("flag")
    if main and os.environ.get(main, "0").strip() != "1":
        rep.blocks.append(f"its own switch is off: set {main}=1 (without it every screen answers \"not found\")")
    parts = sorted(f for f in facts.flags(rep.module) - {main} if os.environ.get(f, "0").strip() != "1")
    if parts:
        rep.warnings.append(f"parts that stay off until their own switch is 1: {', '.join(parts)}")
    for name, what in entry.get("env", {}).items():
        if not is_set(name):
            rep.blocks.append(f"{name} is not set: {what}")
    for name, why in entry.get("env_not_off", {}).items():
        if os.environ.get(name, "").strip().lower() in ("0", "false", "off", "no"):
            rep.blocks.append(f"{name} is off: {why}")


def _providers(rep: Report, entry: dict[str, Any]) -> None:
    """A stand-in is fine for a look by staff; members must never get one, whatever AGORA_ALLOW_FAKE_PROVIDERS says."""
    s = get_settings()
    main = str(entry.get("flag", "")).removeprefix("AGORA_").lower()
    if hasattr(s, main):
        s = s.model_copy(update={main: "1"})  # some stand-ins only count once the module's own switch is on
    fakes = selected_fakes(s)
    for key in [*entry.get("providers", ()), *(["llm"] if facts.uses_ai(rep.module) else [])]:
        if key in fakes:
            text = f"{key} is a stand-in, not the real service: {fakes[key]}"
            if key == "llm":
                text = f"its AI parts would answer with a stand-in: {fakes[key]}"
            (rep.warnings if rep.channel == "labs" else rep.blocks).append(text)


def _audience(rep: Report) -> None:
    if rep.channel == "ga":
        return
    st = release.state()
    wide = release.COHORT_CHANNELS[: release.COHORT_CHANNELS.index(rep.channel) + 1]
    ids = set(st.module_cohorts.get(rep.module, frozenset())).union(*(st.cohorts[c] for c in wide))
    who = f"staff and {len(ids)} invited testers" if ids else "staff only (no testers are listed)"
    rep.effects.append(f"who can open it: {who}, plus sign-in roles agora-{', agora-'.join(wide)}")


def _starts(rep: Report) -> None:
    m = rep.module
    jobs = [f"{j.name} (every {_every(j.interval)})" for j in facts.jobs(m) if j.name not in release.ALWAYS_JOBS]
    if jobs:
        rep.effects.append(f"jobs that start, for all members: {', '.join(jobs)}")
    if heard := facts.handlers(m):
        rep.effects.append(f"reacts from now on, for all members, to: {', '.join(heard)}")
    if kinds := facts.notification_kinds(m):
        rep.effects.append(f"can notify members about: {', '.join(kinds)}")


def _every(seconds: int) -> str:
    for size, unit in ((86400, "day"), (3600, "hour"), (60, "minute")):
        if seconds >= size:
            n = seconds // size
            return unit if n == 1 else f"{n} {unit}s"
    return f"{seconds} seconds"


def preflight(module: str, channel: str) -> Report:
    rep = Report(module, channel)
    entry = release.manifest_entry(module)
    st = release.state()
    if entry.get("money") and not st.payments_activated:
        rep.blocks.append("money feature: stays off until the payment activation gate (AGORA_PAYMENTS_ACTIVATED, docs/RELEASE.md)")
    _requires(rep, entry)
    _switches(rep, entry)
    _providers(rep, entry)
    before = _start_problems()
    with pretend(module, channel):
        rep.blocks += [f"the server would refuse to start: {p}" for p in sorted(_start_problems() - before)
                       if not any(f"{k} is a stand-in" in b for b in [*rep.blocks, *rep.warnings] for k in [p.split(" ", 1)[0]])]
    off = sorted(u for u in facts.uses(module) - set(entry.get("requires", ())) if not release.is_running(u))
    if off:
        rep.warnings.append(f"works together with modules that are off, those parts are missing for now: {', '.join(off)}")
    if note := entry.get("disposition"):
        rep.warnings.append(f"the release plan says: {note}")
    if getattr(sys.modules.get("agora.main"), "FAILED_MODULES", {}).get(module):
        rep.blocks.append("its code does not load on this server (see the api log)")
    _audience(rep)
    _starts(rep)
    feature_state.check(rep, bool(entry.get("money")))
    return rep


def show(rep: Report) -> str:
    head = f"{rep.module} on {rep.channel}: " + ("READY" if rep.ready else f"BLOCKED ({len(rep.blocks)})")
    lines = [head, *(f"  BLOCKS  {b}" for b in rep.blocks), *(f"  note    {w}" for w in rep.warnings),
             *(f"  then    {e}" for e in rep.effects)]
    return "\n".join(lines)


def settings_for(module: str, channel: str) -> list[str]:
    """The lines that switch it on, dependencies first."""
    st, out, todo = release.state(), [], []

    def add(m: str) -> None:
        for r in release.manifest_entry(m).get("requires", ()):
            if r not in todo:
                add(r)
        todo.append(m)

    add(module)
    for m in todo:
        entry = release.manifest_entry(m)
        out += [f"{k}=<{what}>" for k, what in entry.get("env", {}).items() if not is_set(k)]
        key = modulekeys.MODULE_KEYS.get(m)
        if key and not key[1](os.environ.get(key[0], "")):
            out.append(f"{key[0]}=<{key[2]}; this one goes into infra/.env, infra/scripts/gen-secrets.sh writes it>")
        if entry.get("flag") and os.environ.get(entry["flag"], "0") != "1":
            out.append(f"{entry['flag']}=1")
        if WIDTH[st.channel(m)] < WIDTH[channel]:
            out.append(f"AGORA_FEATURE_{m.upper()}={channel}")
    return out


def plan(module: str, channel: str) -> str:
    lines = settings_for(module, channel)
    if not lines:
        return f"{module} is on {release.channel(module)} already; nothing to change."
    return "\n".join([
        f"To switch {module} on for {channel}, put these lines into {FILES}:", *(f"  {x}" for x in lines),
        "Then recreate api and worker. On the small server one command does both, with a check and a way back:",
        f"  sudo infra/deploy/small-server/feature.sh on {module} {channel}",
        f"Check first: python -m agora.ops.feature preflight {module} --channel {channel}"])


def rollback(module: str) -> str:
    also = facts.needed_by(module)
    keeps = [j.name for j in facts.jobs(module) if j.name in release.ALWAYS_JOBS]
    out = [f"To switch {module} off, put this line into {FILES} and recreate api and worker:",
           f"  AGORA_FEATURE_{module.upper()}=off", f"On the small server: sudo infra/deploy/small-server/feature.sh off {module}"]
    if also:
        out.append(f"These need it and go off with it: {', '.join(also)}")
    out.append("Nothing is deleted. Its screens answer \"not found\", its jobs stop, unsent work waits (over a day old: mostly "
               "dropped when it comes back). Export and account deletion still cover its data.")
    if keeps:
        out.append(f"Still running, because they delete or end things on time: {', '.join(keeps)}")
    return "\n".join(out)


def listing() -> str:
    reports = {name: preflight(name, m.channel if m.running else "labs")
               for name, m in sorted(release.state().modules.items()) if m.channel != "core"}
    everywhere = set.intersection(*(set(r.blocks) for r in reports.values())) if reports else set()
    rows = [f"first, for every module: {b}" for b in sorted(everywhere)]
    rows.append(f"{'module':18} {'now':6} {'labs':8} next step")
    for name, rep in reports.items():
        todo = [b for b in rep.blocks if b not in everywhere]
        done = "on" if release.is_running(name) else "ready for staff and testers"
        rows.append(f"{name:18} {release.channel(name):6} {str(len(todo)) + ' to do' if todo else 'ready':8} {todo[0] if todo else done}")
    return "\n".join(rows)


def fingerprints(module: str) -> list[str]:
    """`NAME=<short hash>` of every setting this module depends on: the api and the worker must have the same."""
    want: list[str] = ["AGORA_FEATURES_ENABLED", "AGORA_PAYMENTS_ACTIVATED", "AGORA_SECRETS_KEY"]
    todo = [module]
    for m in todo:
        entry = release.manifest_entry(m)
        todo += [r for r in entry.get("requires", ()) if r not in todo]
        want += [f"AGORA_FEATURE_{m.upper()}", *sorted(facts.flags(m)), *entry.get("env", {})]
        want += [modulekeys.MODULE_KEYS[m][0]] if m in modulekeys.MODULE_KEYS else []
    out = []
    for name in dict.fromkeys(want):
        value = os.environ.get(name, "").strip()
        out.append(f"{name}={hashlib.sha256(value.encode()).hexdigest()[:12] if value else 'unset'}")
    return out


def needs(module: str) -> list[str]:
    """For feature.sh: the channel now, the module's own switch, and the random keys it (or what it requires) needs."""
    out, todo = [f"channel {release.channel(module)}"], [module]
    if flag := release.manifest_entry(module).get("flag"):
        out.append(f"switch {flag}")
    for m in todo:
        entry = release.manifest_entry(m)
        todo += [r for r in entry.get("requires", ()) if r not in todo]
        out += [f"key {k} {m}" for k, what in entry.get("env", {}).items() if what.startswith("random key")]
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m agora.ops.feature", description="Switch one feature on or off, safely.")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    for cmd in ("preflight", "plan", "rollback", "settings", "needs"):
        c = sub.add_parser(cmd)
        c.add_argument("module")
        if cmd in ("preflight", "plan"):
            c.add_argument("--channel", choices=CHANNELS, default="labs")
        if cmd == "preflight":
            c.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    from agora.main import load_modules

    if a.cmd != "list":
        if a.module not in facts.names():
            print(f"there is no module {a.module!r}; see: python -m agora.ops.feature list", file=sys.stderr)
            return 2
        if release.channel(a.module) == "core":
            print(f"{a.module} is part of the core: always on, it cannot be switched", file=sys.stderr)
            return 2
    if a.cmd not in ("needs", "settings"):  # those two read settings only, and scripts ask for them often
        load_modules()
    if a.cmd == "preflight":
        rep = preflight(a.module, a.channel)
        print(json.dumps(asdict(rep) | {"ready": rep.ready}) if a.json else show(rep))
        return 0 if rep.ready else 1
    print({"list": listing, "plan": lambda: plan(a.module, a.channel), "rollback": lambda: rollback(a.module),
           "settings": lambda: "\n".join(fingerprints(a.module)), "needs": lambda: "\n".join(needs(a.module))}[a.cmd]())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

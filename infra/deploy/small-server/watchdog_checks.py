"""What the watchdog (watchdog.py) looks at. Each check returns {name: (ok, detail)}; a detail holds status codes,
numbers, container and job names only: never a log line, an address of a member or any content. Standard library only:
it runs on the server's own Python, outside the containers it watches."""
from __future__ import annotations

import fcntl
import http.client
import os
import shutil
import socket
import ssl
import subprocess
import time
from pathlib import Path

Result = dict[str, tuple[bool, str]]
TIMEOUT = 15
CERT_DAYS = 14
DISK_PERCENT = 85
WORKER_LATE_S = 600
DB_CONNECTION_SHARE = 0.8
ROLLBACK = Path(os.environ.get("AGORA_ROLLBACK_DIR", "/var/lib/agora-rollback"))   # update.sh and feature.sh


def http_get(host: str, path: str, *, connect: str | None = None, port: int = 443, tls: bool = True,
             verify: bool = True) -> tuple[int, bytes, int | None]:
    """(status, start of the body, days left on the certificate). `connect` asks this address for `host` (Caddy on this
    machine); without it the name is looked up like a visitor does."""
    address = connect or host
    days: int | None = None
    if tls:
        context = ssl.create_default_context()
        if not verify:
            context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
        conn: http.client.HTTPConnection = http.client.HTTPSConnection(host, port, timeout=TIMEOUT, context=context)
        sock = socket.create_connection((address, port), TIMEOUT)
        conn.sock = context.wrap_socket(sock, server_hostname=host)
        cert = conn.sock.getpeercert()
        if cert and cert.get("notAfter"):
            days = int((ssl.cert_time_to_seconds(cert["notAfter"]) - time.time()) // 86400)
    else:
        conn = http.client.HTTPConnection(address, port, timeout=TIMEOUT)
    try:
        conn.request("GET", path, headers={"Host": host, "User-Agent": "agora-watchdog"})
        response = conn.getresponse()
        return response.status, response.read(200_000), days
    finally:
        conn.close()


def _failure(exc: BaseException) -> str:
    if isinstance(exc, ssl.SSLCertVerificationError):
        return "certificate not accepted"
    if isinstance(exc, (socket.timeout, TimeoutError)):
        return "no answer in time"
    return f"cannot connect ({type(exc).__name__})"


def web_checks(env: dict[str, str]) -> Result:
    """Each service through Caddy on this machine (as health.sh does), then the public name with its certificate."""
    domain, prefix = env.get("DOMAIN", ""), env.get("AGORA_HOST_PREFIX", "")
    tunnel = env.get("AGORA_INGRESS") == "tunnel"
    local = {"connect": "127.0.0.1", "tls": False, "port": int(env.get("AGORA_TUNNEL_PORT") or 8480)} if tunnel \
        else {"connect": "127.0.0.1", "verify": False}
    pages = (("api", "api", "/readyz", b'"ready":true'), ("website", "app", "/signin", b"<html"),
             ("sign-in", "id", "/realms/agora/.well-known/openid-configuration", b'"issuer"'),
             ("chat", "chat", "/api/v1/server_settings", b'"result":"success"'), ("feed", "social", "/health", b"OK"))
    out: Result = {}
    for name, sub, path, expected in pages:
        try:
            status, body, _ = http_get(f"{prefix}{sub}.{domain}", path, **local)  # type: ignore[arg-type]
            ok = status == 200 and expected in body
            out[name] = (ok, "answers" if ok else f"HTTP {status}")
        except Exception as exc:  # noqa: BLE001 - every failure is the finding
            out[name] = (False, _failure(exc))
    public = "certificate and tunnel" if tunnel else "certificate"
    out[public] = public_check(f"https://{prefix}api.{domain}/healthz", connect=None if tunnel else "127.0.0.1")
    return out


def public_check(url: str, connect: str | None = None, expect: str = "") -> tuple[bool, str]:
    """A https address as a visitor sees it: answers 200 with a certificate that is accepted and not about to end."""
    rest = url.split("://", 1)[-1]
    host, _, path = rest.partition("/")
    name, _, port = host.partition(":")
    try:
        status, body, days = http_get(name, "/" + path, connect=connect, port=int(port or 443))
    except Exception as exc:  # noqa: BLE001
        return False, _failure(exc)
    if status != 200 or expect.encode() not in body:
        return False, f"HTTP {status}"
    if days is not None and days < CERT_DAYS:
        return False, f"certificate ends in {days} days"
    return True, "answers" if days is None else f"answers, certificate good for {days} days"


def resource_checks(disk_paths: tuple[str, ...], meminfo: str = "/proc/meminfo") -> Result:
    out: Result = {}
    # As df counts: what is reserved for root counts neither as used nor as free.
    used = [(100 * u.used // max(u.used + u.free, 1), p) for p in disk_paths if os.path.exists(p)
            for u in [shutil.disk_usage(p)]]
    if used:
        percent = max(used)[0]
        out["disk"] = (percent < DISK_PERCENT, f"{percent}% full")
    try:
        values = {k: int(v.split()[0]) for k, v in (line.split(":", 1) for line in Path(meminfo).read_text().splitlines())}
    except (OSError, ValueError):
        return out  # not Linux (the outside check on a Mac does not look at memory)
    available = 100 * values["MemAvailable"] // values["MemTotal"]
    out["memory"] = (available >= 7, f"{available}% available")
    total = values.get("SwapTotal", 0)
    if total:
        swapped = 100 * (total - values["SwapFree"]) // total
        out["swap"] = (not (swapped >= 60 and available < 15) and swapped < 90, f"{swapped}% used")
    return out


SQL = """select 'worker', coalesce(extract(epoch from now() - max(last_started_at))::int, -1)::text from core_job_runs
union all select 'jobs', coalesce(string_agg(name, ',' order by name), '') from core_job_runs where last_status = 'error'
union all select 'dead', ((select count(*) from event_outbox where status = 'dead')
                        + (select count(*) from core_side_effects where status = 'dead'))::text
union all select 'connections', (select count(*) from pg_stat_activity)::text || '/' || current_setting('max_connections')
"""


def database_checks(run_sql) -> Result:
    """`run_sql(query) -> "name|value" lines`. One query for the worker, its jobs, dead letters and connections."""
    try:
        rows = dict(line.split("|", 1) for line in run_sql(SQL).splitlines() if "|" in line)
        age, failing, dead = int(rows["worker"]), rows["jobs"], int(rows["dead"])
        used, limit = (int(x) for x in rows["connections"].split("/"))
    except Exception as exc:  # noqa: BLE001
        return {"database": (False, f"does not answer ({type(exc).__name__})")}
    late = age < 0 or age > WORKER_LATE_S
    return {
        "database": (True, "answers"),
        "database connections": (used < DB_CONNECTION_SHARE * limit, f"{used} of {limit} in use"),
        "background worker": (not late, "has never run" if age < 0 else f"last job started {age // 60} minutes ago"),
        "scheduled jobs": (not failing, f"failing: {failing}" if failing else "all worked"),
        "stuck deliveries": (dead == 0, f"{dead} given up"),
    }


def container_checks(ps_output: str) -> Result:
    """Lines of `dc ps -a --format '{{.Service}} {{.State}} {{.Health}}'`."""
    bad = []
    seen = 0
    for line in ps_output.split("\n"):
        parts = line.split()
        if len(parts) < 2 or parts[0] == "migrate":
            continue
        seen += 1
        if parts[1] != "running" or (len(parts) > 2 and parts[2] == "unhealthy"):
            bad.append(f"{parts[0]} {parts[2] if len(parts) > 2 else parts[1]}")
    if not seen:
        return {"containers": (False, "none are running")}
    return {"containers": (not bad, ", ".join(sorted(bad)) if bad else f"{seen} running")}


def update_running(base: Path = ROLLBACK) -> bool:
    """update.sh or feature.sh holds its lock. Asked by taking it for a moment, shared (/proc/locks does not list a lock
    whose taker, the `flock` command, has ended when the machine is itself a container)."""
    try:
        with (base / "lock").open() as f:
            fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
        return False
    except BlockingIOError:
        return True
    except OSError:
        return False


def update_check(base: Path = ROLLBACK) -> Result:
    try:
        step = (base / "last" / "step").read_text().strip()
    except OSError:
        return {}
    whole = step in ("", "done", "went-back", "prepared") or update_running(base)
    return {"update": (whole, "none half done" if whole else "stopped half way: update.sh --rollback")}


def run(command: list[str], timeout: int = 40) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)


def server_checks(here: Path, env: dict[str, str]) -> Result:
    """Everything, on the server itself."""
    dc = str(here / "dc")
    out = web_checks(env)
    try:
        ps = run([dc, "ps", "-a", "--format", "{{.Service}} {{.State}} {{.Health}}"])
        out.update(container_checks(ps.stdout))
    except (OSError, subprocess.TimeoutExpired) as exc:
        out["containers"] = (False, f"Docker does not answer ({type(exc).__name__})")

    def psql(query: str) -> str:
        done = run([dc, "exec", "-T", "agora-db", "psql", "-U", env.get("AGORA_DB_USER") or "agora",
                    "-d", env.get("AGORA_DB_NAME") or "agora", "-AtF", "|", "-v", "ON_ERROR_STOP=1", "-c", query])
        if done.returncode:
            raise RuntimeError("query failed")
        return done.stdout

    out.update(database_checks(psql))
    out.update(resource_checks(("/", "/var/lib/docker")))
    out.update(update_check())
    try:
        backup = run([str(here / "backup.sh"), "status"])
        line = next((x for x in backup.stdout.splitlines() if x.startswith(("FAIL", "ok"))), "no answer")
        out["backups"] = (backup.returncode == 0, line.split("backups:", 1)[-1].strip())
    except (OSError, subprocess.TimeoutExpired) as exc:
        out["backups"] = (False, f"cannot be checked ({type(exc).__name__})")
    return out

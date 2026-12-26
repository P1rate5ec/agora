#!/usr/bin/env bash
# The small server's configuration in every mode: tunnel and direct, with and without AGORA_HOST_PREFIX, with the settings
# files as gen-secrets.sh makes them. Compose accepts it; only the intended ports are published; every image has a digest,
# every container a memory cap and bounded logs; the caps and database connections add up; "Connect your AI" addresses
# match what the generated Caddyfile serves. Starts nothing. Needs the docker compose plugin (Caddy checks: the daemon).
# Usage: infra/deploy/small-server/test/config-test.sh
set -uo pipefail
infra="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
docker compose version >/dev/null 2>&1 || { echo "SKIP  no docker compose here"; exit 0; }
work="$(mktemp -d)"; chmod 755 "$work"; trap 'rm -rf "$work"' EXIT
mkdir -p "$work/deploy"; fails=0
for d in .env.example docker-compose.yml scripts env zulip mastodon deploy/small-server; do cp -R "$infra/$d" "$work/$d"; done
rm -f "$work"/env/*.env; cd "$work" || exit 1
./scripts/gen-secrets.sh >/dev/null || exit 1
cp .env base.env
caddy="$(grep -oE 'caddy:2@sha256:[0-9a-f]{64}' docker-compose.yml | head -1)"
daemon=0; docker info >/dev/null 2>&1 && daemon=1
for ingress in direct tunnel; do for prefix in "" agora-; do
  mode="$ingress${prefix:+, prefix $prefix}"
  grep -vE '^(DOMAIN|AGORA_HOST_PREFIX|AGORA_INGRESS)=' base.env >.env
  printf 'DOMAIN=example.test\nAGORA_HOST_PREFIX=%s\nAGORA_INGRESS=%s\n' "$prefix" "$ingress" >>.env
  if ! sh deploy/small-server/dc config --format json >config.json 2>err; then echo "FAIL  $mode: compose refuses it"; head -5 err; fails=$((fails + 1)); continue; fi
  opts=(); [ "$ingress" = direct ] || opts+=(--tunnel); [ -z "$prefix" ] || opts+=(--prefixed)
  python3 deploy/small-server/make-caddyfile.py "$infra/caddy/Caddyfile" Caddyfile ${opts[@]+"${opts[@]}"} >/dev/null || fails=$((fails + 1))
  : >caddy.json
  if [ "$daemon" = 1 ]; then
    docker run --rm -e DOMAIN=example.test -e "AGORA_HOST_PREFIX=$prefix" -e MINIO_MASTODON_BUCKET=feed -v "$work/Caddyfile:/etc/caddy/Caddyfile:ro" \
      "$caddy" caddy adapt --config /etc/caddy/Caddyfile --validate 2>err >caddy.json || { echo "FAIL  $mode: Caddy refuses its file"; tail -3 err; fails=$((fails + 1)); }
  fi
  python3 - "$mode" "$ingress" "$prefix" "$infra" <<'PY' || fails=$((fails + 1))
import json, re, sys
mode, ingress, prefix, infra = sys.argv[1:]
services = json.load(open("config.json"))["services"]
bad = []
want = {("caddy", "127.0.0.1", "8480", 80, "tcp")} if ingress == "tunnel" else {
    ("caddy", "", "80", 80, "tcp"), ("caddy", "", "443", 443, "tcp"), ("caddy", "", "443", 443, "udp")}
want.add(("mailpit", "127.0.0.1", "8025", 8025, "tcp"))
got = {(n, p.get("host_ip", ""), p.get("published", ""), p["target"], p["protocol"]) for n, s in services.items() for p in s.get("ports", [])}
if got != want:
    bad.append(f"published ports are {sorted(got)}, intended {sorted(want)}")
for name, s in services.items():
    own = s.get("image", "").startswith(("agora/api:", "agora/web:"))
    if not own and not re.search(r"@sha256:[0-9a-f]{64}$", s.get("image", "")):
        bad.append(f"{name}: image without a digest")
    if not s.get("mem_limit"):
        bad.append(f"{name}: no memory cap")
    opts = s.get("logging", {}).get("options", {})
    if not {"max-size", "max-file"} <= opts.keys():
        bad.append(f"{name}: its log grows without limit")
    if name != "migrate" and s.get("restart") != "unless-stopped":
        bad.append(f"{name}: does not come back after a restart of the server")
    if s.get("privileged") or any("docker.sock" in str(v.get("source", "")) for v in s.get("volumes", [])):
        bad.append(f"{name}: has the run of the server")
caps = sum(int(s["mem_limit"]) for n, s in services.items() if n != "migrate" and s.get("mem_limit")) / 2**30
if caps > 8.05:
    bad.append(f"memory caps add up to {caps:.1f} GiB")
env = {n: services[n]["environment"] for n in ("api", "worker", "web", "keycloak")}
pool = lambda e: int(e["AGORA_DB_POOL_SIZE"]) + int(e["AGORA_DB_MAX_OVERFLOW"])  # noqa: E731
most = int(re.search(r"max_connections=(\d+)", " ".join(services["agora-db"]["command"]))[1])
used = pool(env["api"]) + pool(env["worker"]) + int(env["keycloak"]["KC_DB_POOL_MAX_SIZE"])
if used + 8 > most:  # 3 reserved for the superuser, 2 for the backup, the migration and a person
    bad.append(f"{used} database connections may be asked for, the database allows {most}")
base = lambda h: f"https://{prefix}{h}.example.test"  # noqa: E731
for n in ("api", "worker"):
    for key, value in {"AGORA_MCP_PUBLIC_URL": base("api") + "/mcp", "AGORA_OAUTH_ISSUER": base("api"), "AGORA_WEB_URL": base("app"),
                       "AGORA_PUBLIC_BASE_URL": base("api"), "AGORA_OIDC_ISSUER": base("id") + "/realms/agora"}.items():
        if env[n].get(key) != value:
            bad.append(f"{n}: {key} is {env[n].get(key)}, not {value}")
    for key in ("AGORA_OUTSIDEEAR_KEY", "AGORA_SKILL_SIGNING_KEY", "AGORA_SECRETS_KEY"):
        if not env[n].get(key) or env[n][key] == "CHANGE_ME":
            bad.append(f"{n}: {key} is empty")
text = open("caddy.json").read()
if text:
    sys.path.insert(0, infra + "/caddy/test")
    from check_sites import AI_PATHS, rewrites
    servers = json.loads(text)["apps"]["http"]["servers"].values()
    sites = {h: r for srv in servers for r in srv["routes"] for m in r.get("match", []) for h in m.get("host", [])}
    hosts = {f"{prefix}{h}.example.test" for h in ("app", "api", "id", "chat", "social", "meet", "media")}
    if not prefix:
        hosts |= {"example.test", "www.example.test"}
    if set(sites) != hosts:
        bad.append(f"Caddy serves {sorted(sites)}")
    found = rewrites(sites.get(f"{prefix}api.example.test", {}))
    bad += [f"Caddy: {p} leads to {found.get(p)}, not {to}" for p, to in AI_PATHS.items() if found.get(p) != to]
    listen = {a for srv in servers for a in srv["listen"]}
    if listen != ({":80"} if ingress == "tunnel" else {":443"}):
        bad.append(f"Caddy listens on {sorted(listen)}")
print("\n".join(f"FAIL  {mode}: {b}" for b in bad) or f"PASS  {mode} (caps {caps:.1f} GiB, {used} of {most} database connections{'' if text else '; Caddy not checked'})")
sys.exit(bool(bad))
PY
done; done
[ "$fails" = 0 ] && echo "config-test: all passed" || { echo "config-test: $fails FAILED"; exit 1; }

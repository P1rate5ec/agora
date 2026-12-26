#!/usr/bin/env bash
# Every CI job, runnable on a developer machine (GitHub Actions on this repo can be blocked by billing; the workflow in
# .github/workflows/ci.yml calls this same script, so a job means the same thing in both places). docs/TESTING.md.
#
#   scripts/ci_local.sh                 the default set: lock-check lint services-sqlite services-postgres concurrency
#                                       migrations web flutter e2e-mock compose edge server-scripts docs portable pip-audit
#   scripts/ci_local.sh <job> [job...]  only those jobs
#   scripts/ci_local.sh lock            regenerate services/requirements*.lock after a pyproject change (needs uv)
#
# Jobs: pip-audit server-scripts lock-check lint services-sqlite services-postgres concurrency migrations web flutter e2e-mock e2e-live compose
#       edge docs portable docker-build container-smoke web-contract (part of web) pg-down. e2e-live (live-local harness: Keycloak, Zulip, Mastodon in containers,
#       ~10 GB of images, ~20 min), docker-build and container-smoke (builds the API and web images and starts them in
#       production mode: scripts/container_smoke.sh) are not in the default set.
# Settings (environment):
#   CI_PY             directory with python/pytest/ruff/alembic (default services/.venv/bin)
#   CI_PG_URL         an existing Postgres 16 + pgvector server (superuser), no database part. Unset (default): the script
#                     starts its own throwaway container agora-ci-pg-<prefix> on CI_PG_PORT (55434), tmpfs, fsync off.
#   CI_PG_PREFIX      prefix of the databases this script creates and drops (default ci): <prefix>_s1.., <prefix>_mig,
#                     <prefix>_conc. They are dropped and recreated on every run.
#   CI_FOLDER_TIMEOUT seconds per test folder before it counts as failed (default 3600; exit code 124 in the log)
#   CI_PARALLEL       pytest processes for the per-folder jobs (default 4; each Postgres worker gets its own database)
#   CI_SHARD          "i/N": run only the i-th of N even parts of the test folders (the CI matrix; default: all)
#   CI_LOGS           folder for per-folder logs (default /tmp/agora-ci)
#   FLUTTER           flutter binary (default: flutter on PATH, else ~/flutter/bin/flutter); job skipped if none
set -uo pipefail
ROOT="${CI_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
SVC="$ROOT/services"
PY="${CI_PY:-$SVC/.venv/bin}"
PG_URL="${CI_PG_URL:-}"
PREFIX="${CI_PG_PREFIX:-ci}"
PAR="${CI_PARALLEL:-4}"
LOGS="${CI_LOGS:-/tmp/agora-ci}"
PG_IMAGE="pgvector/pgvector:pg16@sha256:484e838076e04939d27d3e176e91c86eea96236126023be8d3059761122e579f"
PW_VERSION="1.57.0"
# Always test THIS checkout's code, whichever venv runs it.
export PYTHONPATH="$SVC${PYTHONPATH:+:$PYTHONPATH}"
mkdir -p "$LOGS"
# shellcheck source=lib/portable.sh
. "$(cd "$(dirname "$0")" && pwd)/lib/portable.sh"
RESULTS=()   # one summary line per job, in order
SKIPPED=0    # a job sets it to 1 when it had nothing to run with

log() { printf '\n== %s\n' "$*"; }

# ------------------------------------------------------------------ dependency locks (audit H9)
# One hashed lock per install the project makes: runtime (Docker default), runtime + each EXTRAS combination the
# deployments build (services/Dockerfile picks requirements-<extras>.lock), dev (CI), and the build backend.
LOCKS=(":requirements.lock" "dev:requirements-dev.lock" "embeddings:requirements-embeddings.lock"
       "embeddings,bitcoin:requirements-embeddings-bitcoin.lock")

compile_locks() {  # $1 = output folder; existing pins in it are kept (uv prefers them), new requirements resolved
  local out="$1" spec extras file args x
  command -v uv >/dev/null || { echo "uv not found (pip install uv)"; return 1; }
  for spec in "${LOCKS[@]}"; do
    extras="${spec%%:*}"; file="${spec#*:}"; args=()
    for x in ${extras//,/ }; do args+=(--extra "$x"); done
    (cd "$SVC" && uv pip compile -q pyproject.toml ${args[@]+"${args[@]}"} --universal --python-version 3.12 --generate-hashes \
      --custom-compile-command "scripts/ci_local.sh lock" -o "$out/$file") || return 1
  done
  (cd "$SVC" && echo "setuptools" | uv pip compile -q - --universal --python-version 3.12 --generate-hashes \
    --custom-compile-command "scripts/ci_local.sh lock" -o "$out/requirements-build.lock") || return 1
}

job_lock() { compile_locks "$SVC"; }

job_lock_check() {  # fails when pyproject.toml dependencies changed without regenerating the locks
  local tmp rc=0 f; tmp="$(mktemp -d)"
  cp "$SVC"/requirements*.lock "$tmp"/
  compile_locks "$tmp" || return 1
  for f in "$SVC"/requirements*.lock; do
    diff -u "$f" "$tmp/$(basename "$f")" >/dev/null || { echo "out of date: services/$(basename "$f")"; \
      diff -u "$f" "$tmp/$(basename "$f")" | head -40; rc=1; }
  done
  rm -rf "$tmp"
  [ $rc = 0 ] && echo "locks match services/pyproject.toml" || echo "run: scripts/ci_local.sh lock"
  return $rc
}

PIP_AUDIT_VERSION="2.10.1"
# Known advisories in every locked set; accepted ones are listed, with an expiry date, in services/pip-audit-ignore.txt.
job_pip_audit() {
  local venv="${CI_AUDIT_VENV:-$HOME/.cache/agora-ci-pip-audit-$PIP_AUDIT_VERSION}"
  if ! command -v pip-audit >/dev/null 2>&1; then
    [ -x "$venv/bin/pip-audit" ] || { python3 -m venv "$venv" && "$venv/bin/pip" install -q "pip-audit==$PIP_AUDIT_VERSION"; } || return 1
    PATH="$venv/bin:$PATH" python3 "$ROOT/scripts/pip_audit.py"; return
  fi
  python3 "$ROOT/scripts/pip_audit.py"
}

job_lint() { (cd "$SVC" && "$PY/ruff" check agora tests); }

# ------------------------------------------------------------------ Postgres helpers
pg_dsn() { echo "${PG_URL/postgresql+psycopg:/postgresql:}/$1"; }

pg_ready() { "$PY/python" -c "import psycopg,sys; psycopg.connect(sys.argv[1], connect_timeout=3).close()" \
  "$(pg_dsn postgres)" >/dev/null 2>&1; }

# Without CI_PG_URL the script runs its own throwaway Postgres 16 + pgvector: data on tmpfs, fsync off. Test speed
# only (never for real data): the suite resets ~340 tables before every test, and on a durable, shared server that
# TRUNCATE alone took ~10 s per test here (15x slower than this container).
PG_CONTAINER="agora-ci-pg-${PREFIX}"
ensure_pg() {
  if [ -n "${CI_PG_URL:-}" ]; then
    pg_ready || { echo "no Postgres at $PG_URL"; return 1; }; return 0
  fi
  PG_URL="postgresql+psycopg://postgres:pg@localhost:${CI_PG_PORT:-55434}"
  pg_ready && return 0
  echo "starting throwaway Postgres $PG_CONTAINER on :${CI_PG_PORT:-55434} (scripts/ci_local.sh pg-down removes it)"
  docker rm -f "$PG_CONTAINER" >/dev/null 2>&1 || true
  docker run -d --name "$PG_CONTAINER" --tmpfs /var/lib/postgresql/data:rw,size=4g -e POSTGRES_PASSWORD=pg \
    -p "${CI_PG_PORT:-55434}:5432" "$PG_IMAGE" -c fsync=off -c synchronous_commit=off -c full_page_writes=off \
    -c max_connections=200 >/dev/null || return 1
  for _ in $(seq 1 60); do pg_ready && sleep 2 && pg_ready && return 0; sleep 1; done
  echo "Postgres did not come up"; return 1
}

job_pg_down() { docker rm -f "$PG_CONTAINER" >/dev/null 2>&1; echo "removed $PG_CONTAINER"; }

fresh_db() {  # drop + create database $1 with pgvector
  "$PY/python" - "$(pg_dsn postgres)" "$(pg_dsn "$1")" "$1" <<'EOF' || return 1
import sys, psycopg
admin, target, name = sys.argv[1:]
with psycopg.connect(admin, autocommit=True) as c:
    c.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
    c.execute(f'CREATE DATABASE "{name}"')
with psycopg.connect(target, autocommit=True) as c:
    c.execute("CREATE EXTENSION IF NOT EXISTS vector")
EOF
}

# ------------------------------------------------------------------ services suite, one pytest process per folder
test_folders() {  # every tests/<dir>/ except pg (its own job; it skips without Postgres anyway)
  local d; for d in "$SVC"/tests/*/; do
    d="$(basename "$d")"; case "$d" in __pycache__|pg) continue;; esac; echo "$d"; done
}

run_worker() {  # $1 worker number, $2 backend (sqlite|postgres), rest: folders, slowest first. Each worker takes the next
  local worker="$1" backend="$2"; shift 2                  # folder nobody has claimed. Writes <logs>/<backend>/<folder>.{log,rc}
  local url="" d
  [ "$backend" = postgres ] && url="${PG_URL}/${PREFIX}_s${worker}"
  for d in "$@"; do
    mkdir "$LOGS/$backend/$d.claim" 2>/dev/null || continue
    # timeout: a test that leaves a transaction open blocks the next TRUNCATE on Postgres forever.
    (cd "$SVC" && AGORA_TEST_DATABASE_URL="$url" run_timeout "${CI_FOLDER_TIMEOUT:-3600}" "$PY/pytest" -o addopts= -p no:cacheprovider -q \
      -p no:warnings "tests/$d" >"$LOGS/$backend/$d.log" 2>&1)
    echo $? >"$LOGS/$backend/$d.rc"
  done
}

run_suite() {  # $1 backend
  local backend="$1" i rc=0 d line picked
  local -a folders
  folders=(); while IFS= read -r d; do folders+=("$d"); done < <(test_folders)
  # CI_SHARD=i/N keeps the i-th even part (scripts/test_shards.py); 1/1 is everything, slowest first.
  picked="$("$PY/python" "$ROOT/scripts/test_shards.py" "${CI_SHARD:-1/1}" "${folders[@]}")" || return 1
  folders=(); while IFS= read -r d; do [ -n "$d" ] && folders+=("$d"); done <<<"$picked"
  [ ${#folders[@]} -gt 0 ] || { echo "no test folders in shard ${CI_SHARD:-1/1}"; return 1; }
  rm -rf "${LOGS:?}/$backend"; mkdir -p "$LOGS/$backend"
  if [ "$backend" = postgres ]; then
    ensure_pg || return 1
    for ((i = 1; i <= PAR; i++)); do fresh_db "${PREFIX}_s$i" || return 1; done
  fi
  for ((i = 1; i <= PAR; i++)); do run_worker "$i" "$backend" "${folders[@]}" & done
  wait
  for d in "${folders[@]}"; do
    line="$(grep -E '[0-9]+ (passed|failed|error)' "$LOGS/$backend/$d.log" | tail -n 1)"
    if [ "$(cat "$LOGS/$backend/$d.rc" 2>/dev/null)" = 0 ]; then
      printf '  ok    %-22s %s\n' "$d" "$line"
    else
      [ "$(cat "$LOGS/$backend/$d.rc" 2>/dev/null)" = 124 ] && line="TIMEOUT (CI_FOLDER_TIMEOUT)"
      printf '  FAIL  %-22s %s (log %s)\n' "$d" "${line:-no summary}" "$LOGS/$backend/$d.log"; rc=1
      # Which test and why, here too: on GitHub the log files are only in the artifact.
      grep -E '^(FAILED|ERROR|E  ) ?' "$LOGS/$backend/$d.log" | head -n 40 | cut -c1-300 | sed 's/^/        /'
    fi
  done
  return $rc
}

job_services_sqlite() { run_suite sqlite; }
job_services_postgres() { run_suite postgres; }

job_concurrency() {  # tests/pg: real threads, separate sessions, row locks (skips itself without Postgres)
  ensure_pg || return 1
  [ -n "$(ls "$SVC"/tests/pg/test_*.py 2>/dev/null)" ] || { echo "no tests in services/tests/pg yet"; return 0; }
  fresh_db "${PREFIX}_conc" || return 1
  (cd "$SVC" && AGORA_TEST_DATABASE_URL="${PG_URL}/${PREFIX}_conc" run_timeout 900 "$PY/pytest" -o addopts= \
    -p no:cacheprovider -q -p no:warnings -rs tests/pg)
}

job_migrations() {  # alembic upgrade head + alembic check on an EMPTY Postgres/pgvector database
  ensure_pg || return 1
  fresh_db "${PREFIX}_mig" || return 1
  (cd "$SVC" && AGORA_DATABASE_URL="${PG_URL}/${PREFIX}_mig" "$PY/alembic" upgrade head >"$LOGS/migrations.log" 2>&1 \
    && AGORA_DATABASE_URL="${PG_URL}/${PREFIX}_mig" "$PY/alembic" check 2>&1 | tee -a "$LOGS/migrations.log" | tail -n 3 \
    && grep -q "No new upgrade operations detected" "$LOGS/migrations.log") || { tail -n 30 "$LOGS/migrations.log"; return 1; }
  # Down to base and up again, on Postgres (tests/core/test_migrations.py does the same on SQLite).
  (cd "$SVC" && AGORA_DATABASE_URL="${PG_URL}/${PREFIX}_mig" "$PY/alembic" downgrade base >>"$LOGS/migrations.log" 2>&1 \
    && AGORA_DATABASE_URL="${PG_URL}/${PREFIX}_mig" "$PY/alembic" upgrade head >>"$LOGS/migrations.log" 2>&1) \
    || { echo "downgrade base / upgrade head failed on Postgres"; tail -n 30 "$LOGS/migrations.log"; return 1; }
  # Down to a mid-history merge (7e2c9a4b1d60) and back, then alembic check again: later migrations' downgrades and
  # data steps run on a database that already holds every table.
  (cd "$SVC" && AGORA_DATABASE_URL="${PG_URL}/${PREFIX}_mig" "$PY/alembic" downgrade 7e2c9a4b1d60 >>"$LOGS/migrations.log" 2>&1 \
    && AGORA_DATABASE_URL="${PG_URL}/${PREFIX}_mig" "$PY/alembic" upgrade head >>"$LOGS/migrations.log" 2>&1 \
    && AGORA_DATABASE_URL="${PG_URL}/${PREFIX}_mig" "$PY/alembic" check >>"$LOGS/migrations.log" 2>&1) \
    || { echo "downgrade 7e2c9a4b1d60 / upgrade head / check failed on Postgres"; tail -n 30 "$LOGS/migrations.log"; return 1; }
  echo "upgrade head, check, downgrade base, upgrade head, downgrade 7e2c9a4b1d60, upgrade head, check: ok"
}

# ------------------------------------------------------------------ web, mobile, browser
# Node must match web/.nvmrc / package.json engines (audit Kimi H9); check-node fails fast with a clear message.
job_web() { job_web_contract && (cd "$ROOT/web" && node scripts/check-node.mjs && npm ci --no-audit --no-fund && npm run lint && npm run typecheck \
  && npm test --if-present && npm run build); }

# The API schema the web tests check every call against is the API's real one (scripts/web_contract.py). Needs the
# services dependencies, so the workflow runs it in the services job.
job_web_contract() { "$PY/python" "$ROOT/scripts/web_contract.py"; }

find_flutter() {
  if [ -n "${FLUTTER:-}" ]; then echo "$FLUTTER"; return; fi
  command -v flutter 2>/dev/null && return
  local d; for d in "$HOME/flutter" /home/user/flutter; do [ -x "$d/bin/flutter" ] && { echo "$d/bin/flutter"; return; }; done
}

job_flutter() {  # mobile/ needs Flutter from the main channel (mobile/pubspec.yaml names the commit)
  local fl; fl="$(find_flutter)"
  [ -n "$fl" ] || { echo "SKIP: flutter not installed (set FLUTTER=...)"; SKIPPED=1; return 0; }
  (cd "$ROOT/mobile" && "$fl" --version 2>&1 | sed -n 1p && "$fl" pub get && "$fl" analyze && "$fl" test)
}

playwright_path() {  # Playwright $PW_VERSION + Chromium in a cache folder outside the repo; prints its node_modules
  local dir="${CI_PW_DIR:-$HOME/.cache/agora-ci-playwright}"
  if [ ! -d "$dir/node_modules/playwright" ]; then
    mkdir -p "$dir" && (cd "$dir" && npm init -y >/dev/null && npm i --no-audit --no-fund -s "playwright@$PW_VERSION" \
      >/dev/null) || return 1
  fi
  if ! (cd "$dir" && { npx playwright install --with-deps chromium || npx playwright install chromium; }) \
        >"$LOGS/playwright-install.log" 2>&1; then
    # Playwright's browser CDN can be unreachable (sandboxed networks): fall back to an installed Chrome/Chromium.
    local exe mac="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    exe="$(command -v google-chrome chromium chromium-browser 2>/dev/null | head -n 1)"
    [ -n "$exe" ] || [ ! -x "$mac" ] || exe="$mac"
    [ -n "$exe" ] || { echo "no Chromium: Playwright download failed and none installed" >&2; return 1; }
    echo "Playwright's Chromium download failed; using $exe. Last lines of $LOGS/playwright-install.log:" >&2
    tail -n 5 "$LOGS/playwright-install.log" >&2
    echo "$exe" >"$LOGS/chromium-path"
  fi
  echo "$dir/node_modules"
}

mock_walks() {  # port walk... -- VAR=value...: serve the mock build with these settings and run the walks (NODE_PATH from $nm)
  local port="$1" walks=() pid bad=0 w; shift
  while [ "$1" != "--" ]; do walks+=("$1"); shift; done; shift
  (cd "$ROOT/web" && exec env NEXT_PUBLIC_API_MOCK=1 "$@" npx next start -p "$port" >"$LOGS/e2e-web-$port.log" 2>&1) & pid=$!
  for _ in $(seq 1 60); do curl -sf -o /dev/null "http://localhost:$port/signin" && break; sleep 1; done
  for w in "${walks[@]}"; do
    NODE_PATH="$nm" AGORA_SMOKE_WEB_URL="http://localhost:$port" AGORA_SMOKE_SHOTS="$LOGS/e2e-shots" node "$ROOT/web/e2e/$w.mock.mjs" || bad=1
  done
  kill "$pid" 2>/dev/null; pkill -f "next start -p $port" 2>/dev/null; kill_port "$port"
  return $bad
}

job_e2e_mock() {  # build the web app in mock mode, serve it, walk the main screens, the core journey and the responsive/a11y gates
  local port="${CI_E2E_PORT:-3917}" nm pid rc
  rm -f "$LOGS/chromium-path"
  nm="$(playwright_path)" || { echo "could not install Playwright/Chromium"; return 1; }
  [ -f "$LOGS/chromium-path" ] && export AGORA_SMOKE_CHROMIUM="$(cat "$LOGS/chromium-path")"
  (cd "$ROOT/web" && node scripts/check-node.mjs && { [ -d node_modules ] || npm ci --no-audit --no-fund; } \
    && NEXT_PUBLIC_API_MOCK=1 npx next build >"$LOGS/e2e-build.log" 2>&1) \
    || { tail -n 30 "$LOGS/e2e-build.log"; return 1; }
  (cd "$ROOT/web" && NEXT_PUBLIC_API_MOCK=1 exec npx next start -p "$port" >"$LOGS/e2e-web.log" 2>&1) & pid=$!
  for _ in $(seq 1 60); do curl -sf -o /dev/null "http://localhost:$port/signin" && break; sleep 1; done
  NODE_PATH="$nm" AGORA_SMOKE_WEB_URL="http://localhost:$port" AGORA_SMOKE_SHOTS="$LOGS/e2e-shots" \
    node "$ROOT/web/e2e/smoke.mock.mjs"; rc=$?
  # Core journey (sign-up -> onboarding -> discover -> request -> connection -> group/feed/chat), phone and desktop.
  NODE_PATH="$nm" AGORA_SMOKE_WEB_URL="http://localhost:$port" AGORA_SMOKE_SHOTS="$LOGS/e2e-shots" \
    node "$ROOT/web/e2e/journey.mock.mjs" || rc=$((rc + 1))
  # Responsive + accessibility gates: 8 widths, targets, nav text at 150%, focus, reduced motion, axe in 3 themes.
  NODE_PATH="$nm" AGORA_SMOKE_WEB_URL="http://localhost:$port" \
    node "$ROOT/web/e2e/viewports.mock.mjs" || rc=$((rc + 1))
  # Design consistency: no native select/time, no internal values in member text, tabs under the top bar, one avatar
  # per person, content high enough on desktop (390 and 1280).
  NODE_PATH="$nm" AGORA_SMOKE_WEB_URL="http://localhost:$port" \
    node "$ROOT/web/e2e/consistency.mock.mjs" || rc=$((rc + 1))
  # Phone shell: no sideways scroll, nothing behind the bottom bar.
  NODE_PATH="$nm" AGORA_SMOKE_WEB_URL="http://localhost:$port" node "$ROOT/web/e2e/shell.mock.mjs" || rc=$((rc + 1))
  kill "$pid" 2>/dev/null; pkill -f "next start -p $port" 2>/dev/null; kill_port "$port"
  # The same build with other settings: signed out (dev sign-in) for the waitlist and the invite, then an open chat in a
  # frame with a stand-in chat server.
  mock_walks $((port + 1)) waitlist invite -- NEXT_PUBLIC_DEV_AUTH=1 || rc=$((rc + 1))
  CHAT_EMBED_PORT=$((port + 3)) mock_walks $((port + 2)) chat-embed -- NEXT_PUBLIC_CHAT_EMBED=1 \
    NEXT_PUBLIC_CHAT_URL="http://localhost:$((port + 3))" || rc=$((rc + 1))
  return $rc
}

e2e_live_logs() {  # on failure: container states and the last engine log lines, uploaded with the screenshots
  local out="${LIVE_WEB_SHOTS:-/tmp/agora-ci/live-shots}"
  mkdir -p "$out"
  { docker compose -f "$ROOT/infra/live-local/compose.yml" ps -a
    docker compose -f "$ROOT/infra/live-local/compose.yml" logs --no-color --tail 150
  } >"$out/engine-logs.txt" 2>&1 || true
  echo "e2e-live: container states and engine logs saved to $out/engine-logs.txt" >&2
}

job_e2e_live() {  # one live walk (web/e2e/mvp.live.mjs) against real Keycloak, chat and feed engines in containers
  local nm rc
  rm -f "$LOGS/chromium-path"
  nm="$(playwright_path)" || return 1
  [ -f "$LOGS/chromium-path" ] && export AGORA_SMOKE_CHROMIUM="$(cat "$LOGS/chromium-path")"
  export NODE_PATH="$nm"
  docker image inspect agora-api:dev >/dev/null 2>&1 || docker build -t agora-api:dev "$SVC" || return 1
  "$ROOT/scripts/live_local.sh" up || { e2e_live_logs; "$ROOT/scripts/live_local.sh" down; return 1; }
  # The chat engine takes minutes to boot; `up --wait` follows its image's healthcheck, this also asks its API, because
  # live_web.sh's bootstrap fails on a half-started server.
  "$ROOT/scripts/live_local.sh" wait-zulip
  "$ROOT/scripts/live_web.sh" all; rc=$?
  [ "$rc" -eq 0 ] || e2e_live_logs
  "$ROOT/scripts/live_web.sh" down; "$ROOT/scripts/live_local.sh" down
  return $rc
}

# ------------------------------------------------------------------ infra
job_compose() {
  (cd "$ROOT/infra" && docker compose --env-file .env.example --profile all config -q) || return 1
  python3 -c "import json;json.load(open('$ROOT/infra/keycloak/agora-realm.json'))" || return 1
  # Every image is pinned by digest, except the ones listed here with the reason in the compose file.
  local unpinned; unpinned="$(grep -nE '^[[:space:]]+image:' "$ROOT/infra/docker-compose.yml" | grep -v '@sha256:' \
    | grep -v 'quay.io/minio/minio:')"
  [ -z "$unpinned" ] || { echo "images without a digest in infra/docker-compose.yml:"; echo "$unpinned"; return 1; }
  grep -qF "image: $PG_IMAGE" "$ROOT/infra/docker-compose.yml" \
    || { echo "PG_IMAGE in scripts/ci_local.sh is not the database image of infra/docker-compose.yml: the tests must run on it"; return 1; }
  grep -qE '^FROM \$\{PYTHON_IMAGE\}' "$SVC/Dockerfile" && grep -qE '^ARG PYTHON_IMAGE=.*@sha256:' "$SVC/Dockerfile" \
    || { echo "services/Dockerfile base image is not pinned by digest"; return 1; }
  grep -qE '^ARG NODE_IMAGE=.*@sha256:' "$ROOT/web/Dockerfile" \
    || { echo "web/Dockerfile base image is not pinned by digest"; return 1; }
  # The edge configuration loads on the pinned Caddy image (skipped without a Docker daemon).
  if docker info >/dev/null 2>&1; then
    local caddy_image; caddy_image="$(grep -oE 'caddy:2@sha256:[0-9a-f]{64}' "$ROOT/infra/docker-compose.yml" | head -1)"
    docker run --rm -e DOMAIN=example.test -e ACME_EMAIL=ops@example.test -e MINIO_MASTODON_BUCKET=feed \
      -v "$ROOT/infra/caddy/Caddyfile:/etc/caddy/Caddyfile:ro" "$caddy_image" \
      caddy validate --config /etc/caddy/Caddyfile >/dev/null 2>"$LOGS/caddy-validate.log" \
      || { echo "infra/caddy/Caddyfile does not validate:"; tail -n 5 "$LOGS/caddy-validate.log"; return 1; }
    # Every public host is served, the bare domain and www redirect to the app, headers and log rules everywhere.
    docker run --rm -e DOMAIN=example.test -e ACME_EMAIL=ops@example.test -e MINIO_MASTODON_BUCKET=feed \
      -v "$ROOT/infra/caddy/Caddyfile:/etc/caddy/Caddyfile:ro" "$caddy_image" \
      caddy adapt --config /etc/caddy/Caddyfile 2>/dev/null | python3 "$ROOT/infra/caddy/test/check_sites.py" || return 1
  fi
  # The small server in every mode: ports, digests, memory caps, logs, database connections, "Connect your AI" addresses.
  "$ROOT/infra/deploy/small-server/test/config-test.sh" || return 1
  # The chat engine's e-mail template override is mounted over the engine's own folder: it must come from the pinned
  # engine version (a set generated from another release can break e-mails).
  local zv bv
  zv="$(grep -oE 'zulip-server:[0-9]+\.[0-9]+' "$ROOT/infra/docker-compose.yml" | head -1 | cut -d: -f2)"
  bv="$(grep -oE '[0-9]+\.[0-9]+' "$ROOT/infra/engine-brand/zulip/VERSION" | head -1)"
  [ -n "$zv" ] && [ "$zv" = "$bv" ] || { echo "engine-brand/zulip is from $bv, compose pins $zv: run build-overrides.sh"; return 1; }
  echo "compose config ok, images pinned"
}

# Sign-in limits per visitor address, the forwarded-address trust chain and log retention, on the pinned Caddy and nginx
# images with a stub in Keycloak's place (infra/caddy/test/), about five minutes; needs a Docker daemon.
job_edge() {
  "$ROOT/infra/caddy/test/log-cleanup-test.sh" || return 1
  docker info >/dev/null 2>&1 || { echo "no Docker daemon: the edge test needs one"; return 1; }
  "$ROOT/infra/caddy/test/edge-test.sh" || return 1
  "$ROOT/infra/caddy/test/visitor-test.sh"  # whose address the services see on the small server, tunnel and direct
}

# The server's own scripts with stand-ins for Docker (no root): the small server's update/rollback and mail set-up, and
# the workspace install catalogue with agora-install in fake mode. The server scripts are Linux-only (flock).
job_server_scripts() {
  "$ROOT/infra/deploy/small-server/test/rollback-test.sh" || return 1
  "$ROOT/infra/deploy/small-server/test/mail-test.sh" || return 1
  "$ROOT/infra/deploy/small-server/test/feature-test.sh" || return 1
  "$PY/pytest" -o addopts= -p no:cacheprovider -q --rootdir "$ROOT/infra/workspace-installs" \
    "$ROOT/infra/workspace-installs/tests"
}

# Developer scripts stay runnable on a stock Mac (bash 3.2, BSD tools) as well as on Linux.
job_portable() { "$ROOT/scripts/portable_check.sh"; }

# Docs say what the code says (audit Kimi M11): core list and module count against the release manifest.
job_docs() { python3 "$ROOT/scripts/check_docs.py"; }

# The images a deployment runs, started in production mode on their fakes (audit Kimi H9).
job_container_smoke() { "$ROOT/scripts/container_smoke.sh"; }

job_docker_build() {
  docker build --build-context "infra=$ROOT/infra" -t agora-api:ci "$SVC" \
    && docker build --build-context "infra=$ROOT/infra" --build-arg EXTRAS=embeddings -t agora-api:ci-emb "$SVC"
}

# ------------------------------------------------------------------ main
DEFAULT=(lock-check lint services-sqlite services-postgres concurrency migrations web flutter e2e-mock compose edge server-scripts docs portable pip-audit)
JOBS=("$@"); [ ${#JOBS[@]} -gt 0 ] || JOBS=("${DEFAULT[@]}")
overall=0
for j in "${JOBS[@]}"; do
  fn="job_${j//-/_}"
  declare -F "$fn" >/dev/null || { echo "unknown job: $j"; exit 2; }
  log "$j"
  start=$SECONDS
  SKIPPED=0
  if "$fn"; then result=ok; [ "$SKIPPED" = 0 ] || result=skipped; else result=FAIL; overall=1; fi
  RESULTS+=("$(printf '%-18s %s (%ss)' "$j" "$result" "$((SECONDS - start))")")
done
log "summary"
printf '  %s\n' "${RESULTS[@]}"
exit $overall

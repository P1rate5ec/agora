#!/usr/bin/env bash
# Production-container smoke (audit Kimi H9): build the API and web images exactly as a deployment does, start the
# `core` profile of infra/docker-compose.yml (Postgres + pgvector, Redis, the one-shot migration, API, worker, web)
# in production mode with throwaway secrets, and fail unless every container becomes healthy and the health and
# ready endpoints answer. Nothing outside the machine is contacted: every provider runs on its in-memory fake, and
# each fake is allowed BY NAME below (production refuses to start on a fake that is not listed).
#
#   scripts/container_smoke.sh            build, start, check, remove
#   scripts/ci_local.sh container-smoke   the same, as a CI job
# Settings (environment):
#   SMOKE_API_IMAGE / SMOKE_WEB_IMAGE  use these already-built images instead of building (both or neither)
#   SMOKE_BUILD_ARGS                   extra `docker build` arguments for both images (e.g. a base image that trusts
#                                      a corporate proxy: "--build-arg PYTHON_IMAGE=... --build-arg NODE_IMAGE=...")
#   SMOKE_KEEP=1                       leave the stack up after the checks (remove: docker compose -p agora-smoke down -v)
#   SMOKE_TIMEOUT                      seconds to wait for healthy containers (default 300)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PROJECT="agora-smoke"
TMP="$(mktemp -d)"
API_IMAGE="${SMOKE_API_IMAGE:-agora-api:smoke}"
WEB_IMAGE="${SMOKE_WEB_IMAGE:-agora-web:smoke}"
# Fakes this stack runs on knowingly. Keep in step with the production check (services/agora/core/config.py
# selected_fakes): a new fake behind a launch-core module makes the API refuse to start here until it is listed.
FAKES="llm,chat,feed,embeddings,integrations,rosetta,publishing_orcid"

dc() { docker compose -p "$PROJECT" --project-directory "$ROOT/infra" --env-file "$TMP/.env" \
  -f "$ROOT/infra/docker-compose.yml" -f "$TMP/smoke.yml" --profile core "$@"; }

cleanup() {
  local rc=$?
  if [ "$rc" != 0 ]; then
    echo "--- container states"; dc ps -a || true
    echo "--- last log lines"; dc logs --no-color --tail 60 || true
  fi
  [ "${SMOKE_KEEP:-}" = 1 ] || dc down -v --remove-orphans >/dev/null 2>&1 || true
  rm -rf "$TMP"
  exit "$rc"
}
trap cleanup EXIT

# ---- throwaway configuration: the example env with random secrets and a non-local public name
rand() { openssl rand -hex 24; }
while IFS= read -r line; do
  case "$line" in
    AGORA_SECRETS_KEY=*) echo "AGORA_SECRETS_KEY=$(openssl rand -base64 32 | tr '+/' '-_')" ;;
    *=CHANGE_ME) echo "${line%%=*}=$(rand)" ;;
    DOMAIN=*) echo "DOMAIN=smoke.agora.example" ;;  # production refuses localhost public addresses
    AGORA_ALLOW_FAKE_PROVIDERS=*) echo "AGORA_ALLOW_FAKE_PROVIDERS=$FAKES" ;;
    *) echo "$line" ;;
  esac
done <"$ROOT/infra/.env.example" >"$TMP/.env"
grep -q '^AGORA_ENV=production$' "$TMP/.env" || { echo "infra/.env.example no longer sets AGORA_ENV=production"; exit 1; }

# The images under test, and the few settings a stack without engines, push keys or a timestamp authority needs.
# Nothing here loosens a production check: each line is the documented way to run that feature knowingly without
# its outside service. No per-service env files are read (a developer's own infra/env/*.env must not leak in).
cat >"$TMP/smoke.yml" <<EOF
x-smoke-env: &smoke-env
  AGORA_PUSH_DISABLED: "true"
  AGORA_SEAL_ALLOW_SELF_ATTESTED: "true"
  AGORA_ZULIP_URL: ""
  AGORA_MASTODON_URL: ""
  AGORA_MASTODON_PUBLIC_URL: ""
  # Member data keys: the file key service on a memory-only folder (a deployment uses the key service chosen in
  # docs/security/KEYS_AND_ERASURE.md; the dev in-memory one is refused in production).
  AGORA_KEY_SERVICE: local_file
  AGORA_KEY_DIR: /run/agora-keys
x-smoke-keys: &smoke-keys ["/run/agora-keys:uid=10001,gid=10001,mode=0700"]
services:
  api:
    image: $API_IMAGE
    pull_policy: never
    env_file: !reset []
    environment: *smoke-env
    tmpfs: *smoke-keys
  migrate:
    image: $API_IMAGE
    pull_policy: never
  worker:
    image: $API_IMAGE
    pull_policy: never
    env_file: !reset []
    environment: *smoke-env
    tmpfs: *smoke-keys
  web:
    image: $WEB_IMAGE
    pull_policy: never
EOF

# ---- build (the same contexts and arguments as infra/docker-compose.yml)
if [ -z "${SMOKE_API_IMAGE:-}" ] || [ -z "${SMOKE_WEB_IMAGE:-}" ]; then
  # shellcheck disable=SC2086
  docker build ${SMOKE_BUILD_ARGS:-} --build-context "infra=$ROOT/infra" -t "$API_IMAGE" "$ROOT/services"
  # shellcheck disable=SC2086
  docker build ${SMOKE_BUILD_ARGS:-} -t "$WEB_IMAGE" "$ROOT/web"
fi

# ---- the images carry no secrets and do not run as root
for img in "$API_IMAGE" "$WEB_IMAGE"; do
  if docker image inspect "$img" --format '{{join .Config.Env "\n"}}' \
      | grep -iE '^[A-Z0-9_]*(SECRET|PASSWORD|TOKEN|API_KEY|PRIVATE_KEY)[A-Z0-9_]*=.'; then
    echo "FAIL: $img has a secret-looking variable baked in"; exit 1
  fi
  user="$(docker image inspect "$img" --format '{{.Config.User}}')"
  case "$user" in ""|0|root|0:*|root:*) echo "FAIL: $img runs as root (USER '$user')"; exit 1 ;; esac
done
for d in workspace-templates workspace-installs/catalog.json; do
  docker run --rm --entrypoint test "$API_IMAGE" -e "/app/infra/$d" \
    || { echo "FAIL: $API_IMAGE has no /app/infra/$d (build it with --build-context infra=infra)"; exit 1; }
done

# ---- start: `--wait` returns only when every container is healthy (or, for the migration, finished with 0)
dc down -v --remove-orphans >/dev/null 2>&1 || true
dc up -d --no-build --wait --wait-timeout "${SMOKE_TIMEOUT:-300}"

# ---- checks, from inside the containers (the core profile publishes no port)
api_get() {  # prints "<status> <body>"
  dc exec -T api python - "$1" <<'EOF'
import sys, urllib.error, urllib.request
try:
    with urllib.request.urlopen("http://127.0.0.1:8000" + sys.argv[1], timeout=10) as r:
        print(r.status, r.read().decode()[:400])
except urllib.error.HTTPError as e:
    print(e.code, e.read().decode()[:400])
EOF
}
expect() {  # $1 path, $2 status, $3 text that must be in the body
  local got; got="$(api_get "$1")"
  case "$got" in
    "$2 "*"$3"*) echo "ok    api $1 -> $2" ;;
    *) echo "FAIL  api $1: wanted $2 with '$3', got: $got"; exit 1 ;;
  esac
}
expect /healthz 200 '"status":"ok"'
expect /readyz 200 '"ready":true'
expect /v1/features 200 ''
expect /docs 404 ''            # API docs are off in production
expect /openapi.json 404 ''
expect /v1/admin/health 401 '' # staff routes need a sign-in

web_status="$(dc exec -T web node -e \
  'fetch("http://127.0.0.1:3000/signin").then(r=>r.text().then(t=>console.log(r.status, /Agora/.test(t)?"agora":"no-title")))')"
[ "$web_status" = "200 agora" ] || { echo "FAIL  web /signin: $web_status"; exit 1; }
echo "ok    web /signin -> 200"

# The worker has no port: it must still be running (not restarting) and must have passed the same start check.
sleep 5
state="$(docker inspect -f '{{.State.Status}} {{.RestartCount}}' "$(dc ps -q worker)")"
[ "$state" = "running 0" ] || { echo "FAIL  worker state: $state"; exit 1; }
if dc logs --no-color worker api 2>&1 | grep -E "unsafe settings|Traceback"; then
  echo "FAIL  start-up errors in the logs"; exit 1
fi
echo "ok    worker running"
[ "$(dc ps -a --format '{{.Service}} {{.ExitCode}}' | grep '^migrate ')" = "migrate 0" ] \
  || { echo "FAIL  migration did not finish with 0"; exit 1; }
echo "ok    migrate finished (alembic upgrade head)"
echo "container smoke: ok"

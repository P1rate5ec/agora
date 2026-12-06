#!/usr/bin/env bash
# Turn on the real secure analysis sandbox (compose.sandbox.yml) for the private test server. Idempotent; never
# prints a key. Usage (on the server, from infra/): sudo deploy/test-server/sandbox-setup.sh [env|image|all]
#   env    keys + settings in .env and env/*.env (run before (re)creating api, worker, exec-worker, ng-executor)
#   image  load the digest-pinned job image into the sandbox daemon (exec-docker must be up; it has no network)
set -euo pipefail
cd "$(dirname "$0")/../.."
what="${1:-all}"
IMAGE=python:3.12-alpine
DIGEST=sha256:c5ba3deef00c7758561a0f03c26f44f10589263d40e732b8748e0d1f38f6dd89
# Features that now run on the real sandbox: off the accepted-fakes list.
REAL_KEYS="neutralground travelinganalysis score referee lookthenpay"

kv() {  # kv <file> <KEY> <value>: set or append, no output
  local f="$1" k="$2" v="$3"
  touch "$f"
  if grep -q "^$k=" "$f"; then
    local tmp; tmp="$(mktemp)"; awk -v k="$k" -v v="$v" 'index($0, k "=") == 1 {print k "=" v; next} {print}' "$f" >"$tmp"
    cat "$tmp" >"$f"; rm -f "$tmp"
  else printf '%s=%s\n' "$k" "$v" >>"$f"; fi
}
get() { [ -f "$1" ] && sed -n "s/^$2=//p" "$1" | head -1 || true; }

setup_env() {
  local priv pub der
  priv="$(get env/api-transitional.env AGORA_NEUTRALGROUND_JOB_SIGNING_KEY)"
  pub="$(get env/ng-executor.env AGORA_NEUTRALGROUND_JOB_VERIFY_KEY)"
  if [ -z "$priv" ] || [ -z "$pub" ]; then  # Ed25519: raw 32-byte seed / public key, base64 (jobspec.py format)
    der="$(mktemp)"; chmod 600 "$der"
    openssl genpkey -algorithm ed25519 -outform DER -out "$der" 2>/dev/null
    priv="$(tail -c 32 "$der" | base64 -w0)"
    pub="$(openssl pkey -inform DER -in "$der" -pubout -outform DER 2>/dev/null | tail -c 32 | base64 -w0)"
    rm -f "$der"
  fi
  # Callers (API, general worker, exec-worker): container provider through the remote executor, signing key.
  for f in env/api-transitional.env env/worker-transitional.env env/exec-worker.env; do
    kv "$f" AGORA_NEUTRALGROUND_PROVIDER container
    kv "$f" AGORA_NEUTRALGROUND_EXECUTOR remote
    kv "$f" AGORA_NEUTRALGROUND_EXECUTOR_URL http://ng-executor:8790
    # The link is the internal Docker network "exec" (no route out, only api/worker/exec-worker/ng-executor on it).
    kv "$f" AGORA_NEUTRALGROUND_EXECUTOR_ALLOW_HTTP 1
    kv "$f" AGORA_NEUTRALGROUND_IMAGE "$IMAGE"
    kv "$f" AGORA_NEUTRALGROUND_IMAGE_DIGEST "$DIGEST"
    kv "$f" AGORA_NEUTRALGROUND_JOB_SIGNING_KEY "$priv"
    kv "$f" AGORA_TA_RUNNER container
    kv "$f" AGORA_SCORE_SCORER ground
    kv "$f" AGORA_REFEREE_RUNNER ground
    kv "$f" AGORA_LTP_GROUND sealed
  done
  # exec-worker runs only neutralground.* jobs but still passes the general production check: same answers as the
  # other workers for push, seals and the key service (it never encrypts anything itself).
  for kvp in AGORA_PUSH_DISABLED=true AGORA_SEAL_ALLOW_SELF_ATTESTED=true AGORA_KEY_SERVICE=local_file \
             AGORA_KEY_DIR=/app/.cache/agora-keys; do kv env/exec-worker.env "${kvp%%=*}" "${kvp#*=}"; done
  # Executor: public key only.
  kv env/ng-executor.env AGORA_NEUTRALGROUND_JOB_VERIFY_KEY "$pub"
  kv env/ng-executor.env AGORA_NEUTRALGROUND_IMAGE "$IMAGE"
  kv env/ng-executor.env AGORA_NEUTRALGROUND_IMAGE_DIGEST "$DIGEST"
  chmod 600 env/api-transitional.env env/worker-transitional.env env/exec-worker.env env/ng-executor.env
  # .env: the sandbox features are real now; only exec-worker runs the @exec jobs.
  local fakes out="" k
  fakes="$(get .env AGORA_ALLOW_FAKE_PROVIDERS)"
  for k in ${fakes//,/ }; do [[ " $REAL_KEYS " == *" $k "* ]] || out="${out:+$out,}$k"; done
  kv .env AGORA_ALLOW_FAKE_PROVIDERS "$out"
  local ex; ex="$(get .env AGORA_WORKER_EXCLUDE)"
  [[ ",$ex," == *",@exec,"* ]] || kv .env AGORA_WORKER_EXCLUDE "${ex:+$ex,}@exec"
  echo "sandbox env ready (keys present, not shown)"
}

load_image() {
  local dc=(docker compose -f docker-compose.yml)
  for f in deploy/test-server/compose.*.yml; do dc+=(-f "$f"); done
  if "${dc[@]}" exec -T exec-docker docker image inspect "$IMAGE@$DIGEST" >/dev/null 2>&1; then
    echo "job image already in the sandbox daemon"; return
  fi
  docker pull -q "$IMAGE@$DIGEST" >/dev/null
  docker save "$IMAGE@$DIGEST" | "${dc[@]}" exec -T exec-docker docker load -q
  # Saved by digest it loads untagged; the name makes "$IMAGE@$DIGEST" resolve (the digest still has to match).
  "${dc[@]}" exec -T exec-docker docker tag "$DIGEST" "$IMAGE"
  "${dc[@]}" exec -T exec-docker docker image inspect --format '{{.Id}}' "$IMAGE@$DIGEST"
}

case "$what" in
  env) setup_env ;;
  image) load_image ;;
  all) setup_env; load_image ;;
  *) echo "usage: $0 [env|image|all]" >&2; exit 2 ;;
esac

#!/usr/bin/env bash
# Create infra/.env from infra/.env.example and replace every CHANGE_ME with a strong random value.
# Re-running (every upgrade) appends the settings .env.example has gained since, secrets filled in, and never changes a
# value that is already there: a line is only rewritten while it still says CHANGE_ME. Pass --force to start over.
# Prints setting names only, never values.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
if [[ "${1:-}" == "--force" || ! -f .env ]]; then cp .env.example .env; fi
chmod 600 .env
tmp=""
trap '[[ -z "$tmp" ]] || rm -f "$tmp"' EXIT
rand() { openssl rand -hex "${1:-32}"; }
secret_for() {  # secret_for <name>: a random value of the shape that setting needs
  case "$1" in
    # Mastodon ActiveRecord encryption keys and Rails secrets: long hex.
    MASTODON_SECRET_KEY_BASE|MASTODON_OTP_SECRET|ZULIP_SECRET_KEY) rand 64 ;;
    # MinIO secret keys must be >= 8 chars; access keys are alphanumeric.
    MINIO_APP_ACCESS_KEY) rand 10 ;;
    # Fernet key: urlsafe base64 of 32 random bytes.
    AGORA_SECRETS_KEY|AGORA_OUTSIDEEAR_KEY) openssl rand -base64 32 | tr '+/' '-_' ;;
    # Ed25519 seed: base64 of 32 random bytes.
    AGORA_SKILL_SIGNING_KEY) openssl rand -base64 32 ;;
    *) rand 24 ;;
  esac
}
# Settings the example has and .env does not (a server set up before they existed): copied with their example value.
has() { grep -qE "^[[:space:]]*(export[[:space:]]+)?$1[[:space:]]*(=|$)" .env; }
# These two lived in env/api-transitional.env before infra/.env: an old value there is carried over, never replaced.
carried_over() {
  case "$1" in AGORA_OUTSIDEEAR_KEY|AGORA_SKILL_SIGNING_KEY) ;; *) return 1 ;; esac
  [[ -f env/api-transitional.env ]] || return 1
  local old; old="$(sed -n "s/^$1=//p" env/api-transitional.env | tail -n 1)"
  [[ -n "$old" && "$old" != CHANGE_ME ]] || return 1
  printf '%s' "$old"
}
added=()
while IFS= read -r line || [[ -n "$line" ]]; do
  [[ "$line" =~ ^([A-Za-z_][A-Za-z0-9_]*)= ]] || continue
  name="${BASH_REMATCH[1]}"
  has "$name" && continue
  if old="$(carried_over "$name")"; then line="$name=$old"; fi
  added+=("$line")
done <.env.example
if ((${#added[@]})); then
  [[ ! -s .env || -z "$(tail -c1 .env)" ]] || echo >>.env  # the last line may lack its newline
  { echo; echo "# Added by gen-secrets.sh from .env.example"; printf '%s\n' "${added[@]}"; } >>.env
  for line in "${added[@]}"; do echo "added to infra/.env: ${line%%=*}"; done
fi
tmp="$(mktemp .env.XXXXXX)"
while IFS= read -r line || [[ -n "$line" ]]; do
  if [[ "$line" == *=CHANGE_ME && "$line" != \#* ]]; then
    key="${line%%=*}"
    val="$(secret_for "$key")"
    line="$key=$val"
  fi
  printf '%s\n' "$line" >>"$tmp"
done <.env
mv "$tmp" .env; tmp=""
chmod 600 .env
# A secret somebody emptied on purpose stays empty; say so, because the feature behind it is off.
while IFS= read -r line || [[ -n "$line" ]]; do
  [[ "$line" == *=CHANGE_ME && "$line" != \#* ]] || continue
  if grep -qE "^${line%%=*}=[[:space:]]*$" .env; then
    echo "still empty in infra/.env: ${line%%=*} (to fill it, set it to CHANGE_ME and run this again)"
  fi
done <.env.example
# Per-service env files (infra/env/*.env.example -> *.env): same CHANGE_ME replacement, existing files are kept. A name
# that is in several files gets ONE value: the worker reads what the API stored under that key.
shared() {  # shared <name>: the value another env file has already
  local f v
  for f in env/*.env; do
    [[ -f "$f" ]] || continue
    v="$(sed -n "s/^$1=//p" "$f" | tail -n 1)"
    if [[ -n "$v" && "$v" != CHANGE_ME ]]; then printf '%s' "$v"; return 0; fi
  done
  return 1
}
for ex in env/*.env.example; do
  [[ -e "$ex" ]] || continue
  f="${ex%.example}"
  [[ -f "$f" ]] || cp "$ex" "$f"
  chmod 600 "$f"
  tmp="$(mktemp .env.XXXXXX)"
  while IFS= read -r line || [[ -n "$line" ]]; do
    if [[ "$line" == *=CHANGE_ME ]]; then line="${line%%=*}=$(shared "${line%%=*}" || rand 24)"; fi
    printf '%s\n' "$line" >>"$tmp"
  done <"$f"
  mv "$tmp" "$f"; tmp=""; chmod 600 "$f"
done
echo "infra/.env written. Still empty by design: VAPID keys, bridge bot credentials, OAuth client ids (see docs/RUNBOOK.md)."

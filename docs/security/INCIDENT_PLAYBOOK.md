# Incident playbook: kill switches, credential revocation, evidence

Status: 2026-12-06, written with the `tripwire` module (lane 8 of the security hardening pass). Commands below use
`$API=https://api.<domain>` and `$ADMIN` = a Keycloak access token of a **human** realm admin. Every tripwire route
needs both admin and human (an AI agent with the admin role gets 403).

## 0. Who
- **Incident lead**: any Agora staff admin (Keycloak realm role `admin` or `users.is_admin`). One person declares the
  incident, writes the timeline, and is the only one who turns switches back off.
- **Second person**: verifies each step independently (two-person rule for undo, not for pausing: anyone may pause).
- **Host operator**: someone with SSH to the API host, for the break-glass env var and evidence capture.
- AI agents (Agora's own or members') never flip switches, revoke credentials or touch evidence. They may summarise
  logs that a human hands them, outside the production host.

## 1. Pause first (minutes 0-5)
Pausing is cheap and reversible; do it before investigating. Each change is written to `event_log`
(`tripwire.switch_changed`) and every admin gets a notification.

| Switch | Pauses | Wired by |
|---|---|---|
| `agents` | Agora's own and members' agents acting | agents / byoagent lanes |
| `execution` | code execution, workspaces, analysis runs | execution lanes |
| `exports` | data exports and downloads of group content | export lanes |
| `payments` | money movement: checkouts, wallet charges/transfers, pool cover, escrow fund/approve/cosign/resolution/auto-release and time-outs | tripwire (this lane) |
| `agent_grants` | new agent tokens / OAuth grants / scope increases | byoagent lane |
| `signups` | new members, and invite e-mails waiting to go out (members are not affected) | account, waitlist |

Guarded actions answer **HTTP 503 `{"detail": "paused by operator"}`**; `signups` answers 403 with code `paused`.

```sh
# all at once (repeat per name: agents execution exports payments agent_grants signups)
curl -X PUT "$API/v1/tripwire/switches/payments" -H "Authorization: Bearer $ADMIN" \
     -H 'Content-Type: application/json' -d '{"on": true, "reason": "INC-2026-xx: suspected token theft"}'
curl "$API/v1/tripwire/switches" -H "Authorization: Bearer $ADMIN"      # verify: "on": true for each
```

**Break-glass (API/DB down, admin auth broken, or you cannot trust the DB):** on the API host set
`AGORA_KILL_SWITCHES=agents,execution,exports,payments,agent_grants` in the service environment
(`infra/.env` / systemd drop-in / compose `environment:`) and restart the API container(s). The value is read on
every check and wins over the DB; it is shown as `"env_forced": true` in `GET /v1/tripwire/switches`.
Note: if the DB is unreachable and a switch is NOT in the env var it reads as off (the guarded action then fails on
the DB anyway); for an outage-proof pause always use the env var.

**Verify** each pause from outside: e.g. `POST $API/v1/payments/wallets/<id>/checkout` with a test account gives 503.

## 2. Revoke credentials (minutes 5-30)
In this order, and record each in the timeline:
1. **Member agent tokens**: owner route `POST /v1/byoagent/agents/{id}/revoke` (human owner) or, for staff, the
   byoagent admin revoke once that lane ships it. Honeytoken hits record which agent to revoke in `GET /v1/tripwire/hits`.
2. **User sessions**: Keycloak admin console -> Realm `agora` -> Users -> user -> Sessions -> *Sign out*, or
   Realm -> Sessions -> *Sign out all* for a platform-wide reset. Access tokens stay valid until expiry (keep the
   Keycloak access-token lifespan short, see NEEDS_HUMAN).
3. **Platform secrets** (rotate, then restart): `AGORA_INTERNAL_WEBHOOK_SECRET`, `AGORA_SECRETS_KEY` (re-seal
   needed), Zulip bot/admin API keys, `AGORA_MASTODON_ADMIN_TOKEN`, Stripe / BTCPay keys and webhook secrets,
   Vultr / S3 / Headscale keys, Anthropic key. Rotate at the provider first, then update the env.
4. **SSH**: remove unknown keys from `authorized_keys` on every host; rotate deploy keys.
Do **not** delete accounts or data during an incident: it destroys evidence and may breach member rights.

## 3. Preserve evidence off-host (minutes 10-60)
Assume the host is compromised; never only copy evidence to the same host.
- Snapshot the VPS disks at the provider (Vultr snapshot) before any cleanup.
- `pg_dump --format=custom` of the Agora DB, plus `event_log`, `tripwire_hits`, `byoagent_audit` as CSV, streamed
  straight to an off-host, write-once location (e.g. object storage bucket with object lock, or an operator laptop
  over `ssh host 'pg_dump ...' > file`), then `sha256sum` the files and write the hashes in the incident timeline.
- Caddy access logs, `docker logs` of api/keycloak/zulip/mastodon, Keycloak admin events, provider audit logs
  (Stripe, Vultr, GitHub). Copy, hash, store off-host.
- Agora stores only IP prefixes + keyed hashes for tripwire hits; full IPs exist only in Caddy logs, which have
  their own retention: grab them early.
- Record who accessed the evidence and when (chain of custody), and keep it access-restricted: it contains
  members' personal data.

## 4. Investigate and decide
Use `GET /v1/tripwire/hits`, `event_log`, audit tables. Personal-data breach? The controller has 72 hours to notify
the supervisory authority (GDPR Art. 33) and must inform affected members without undue delay when the risk is high:
escalate to the human owner / counsel immediately (see NEEDS_HUMAN).

## 5. Undo (two people)
Only after the cause is contained and credentials rotated. One switch at a time, payments last.
```sh
curl -X PUT "$API/v1/tripwire/switches/exports" -H "Authorization: Bearer $ADMIN" \
     -H 'Content-Type: application/json' -d '{"on": false, "reason": "INC-2026-xx: contained, keys rotated"}'
```
Remove names from `AGORA_KILL_SWITCHES` and restart, or the env keeps forcing them on. Verify with
`GET /v1/tripwire/switches` (`on` false and `env_forced` false). After `payments` is off, escrow time-outs that were
held run on the next `tick`; review `GET /v1/escrow/...` deals that were mid-flight. Governance resolutions that
arrived while paused were refused (logged) and must be re-applied with `POST /v1/escrow/disputes/{id}/apply-split`.

## 6. Afterwards
Blameless post-mortem within a week; retire any honeytoken that fired (`POST /v1/tripwire/honeytokens/{id}/retire`)
and mint a fresh one for that placement.

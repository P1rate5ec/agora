# Monitoring, log shipping and the security event store

Status: 2026-12-06, design plus config. **Nothing here has been run against real servers.** `promtool`,
`vector` and `loki` were not available where this was written: the YAML files parse (checked with a Python YAML
loader) and the alert rules were checked for structure and bracket balance by script, not by `promtool check rules`.
Config lives in `infra/monitoring/`. Placeholders (`*.mgmt.invalid`, `*.example.invalid`) are not real hosts.

## 0. What runs on the one small server (light version, 2026-12-25)

The stack below (Prometheus, Loki, Vector, a telemetry host) does not fit a 2 CPU / 8 GB machine and stays the design
for a larger set-up. On the small server:

| Need | How | Where |
|---|---|---|
| Tell the owner within minutes | `watchdog.py`, systemd timer every 2 minutes; e-mail and/or webhook on change of state | `infra/deploy/small-server/README.md` |
| Server entirely down | `watchdog.py outside` on another machine, or a dead man's switch (`WATCH_PING_URL`) | same |
| Errors in members' apps | `POST /v1/support/crash`: app, release, screen pattern, code; opt-out in both apps | `modules/support/README.md` |
| Slow routes, error rate, queues | hourly counts in the database (`core/metrics.py`, 35 days), staff "Health" tab | `modules/staffaudit/README.md` |
| First week of a new feature | keyed member hashes for 7 days, then ranges of five only | same |

Not covered by the light version: log shipping off the server, a tamper-proof event store, alerts on sign-in failure
spikes or tripwire hits (the tripwire module tells admins in the app itself).

## 1. Principles
- Telemetry leaves the production hosts **already redacted** and lands on a separate telemetry host that production
  admins do not control alone (TARGET_ARCHITECTURE.md, telemetry zone). An attacker who owns the app host must not
  be able to silence or rewrite the alarms or the evidence.
- Least data in logs (CLAUDE.md privacy defaults; OPSEC P1-2): no IP addresses, e-mail addresses, tokens, query
  strings, request/response bodies or message text. Today's code already logs method, path, status and duration only.
- Two stores with different rules: **app/proxy logs** (searchable, short, 14 days) and the **security event store**
  (small, append-only, long: 400 days; money, moderation, key changes, staff actions, tripwire, kill switches).
- Alerts carry counts and names, never content. A page is only for something a human must act on tonight.

## 2. What exists in the code today (grep of `services/agora`, 2026-12-06)
| Signal | Where | Form |
|---|---|---|
| Access log per request | `core/http.py` (logger `agora.http`): `rid=<id> METHOD /path STATUS 12.3ms` | plain text; path only, no query, no IP, no body |
| 429 for anonymous rate limit | `core/http.py` `AnonRateLimiter` | response only, not logged or counted |
| Worker log line format | `worker.py:132` `logging.basicConfig(... "%(asctime)s %(levelname)s %(name)s %(message)s")` | plain text; the API has no logging config of its own (uvicorn defaults) |
| Dead-lettered events | `core/events.py:238` `log.error("event %s (%s) dead-lettered after %d attempts")`; DB: `event_outbox.status='dead'` | log + table |
| Tripwire hit | `tripwire/honeytokens.py:177` `log.warning("tripwire hit ...")`; table `tripwire_hits` (ip_prefix + keyed ip_hash, no secret); event `tripwire.hit`; admin notification | log + table + event |
| Kill switch changes | `tripwire/switches.py:87` publishes `tripwire.switch_changed`, notifies admins; table `tripwire_switches` | event + table (no log line) |
| Payment webhook mismatch | `payments/checkout.py:100,103` `log.warning("... differs / currency mismatch ...; not credited")` | log |
| LLM usage and budget | `agents_usage` rows (tokens, `cost_usd`); `agents/runtime.py:42` `BudgetExceeded` (HTTP 429 "AI budget exceeded") | table + response only |
| Referee erasure state | `referee_sessions.erased_at` / `key_destroyed_at` | table (KEYS_AND_ERASURE.md checklist) |
| Health | `/healthz` (public, minimal), `/readyz` (DB, modules), `/v1/admin/health` | HTTP |
| Audit trails | `byoagent_audit`, `agents_audit`, `escrow_events`, `referee_audit`, `workspaces_events`, `vault_access_log`, seal chain | tables (not shipped anywhere) |
| Keycloak events | realm has `eventsEnabled` with LOGIN, LOGIN_ERROR, REGISTER, ... (30 day expiry) | in Keycloak's DB; not shipped |

**Not in the code:** any `/metrics` endpoint or Prometheus client; JSON logging; an `agora.audit` logger; auth-failure
logging in `core/auth.py` (no log call there); a payments reconciliation job (HARDENING_PLAN B3); a counter for
budget refusals; a log line for kill-switch changes; Caddy metrics (`metrics` is not enabled; the filtered access
log goes to a file in the caddy-data volume, not to the shipper). The sign-in edge logs one JSON line per refused request
(`"edge":"identity","refused":"form|token|page"`, no address): a rise means somebody is guessing or a room is too big.

## 3. How the design copes, and what must be added
Today's signals are turned into metrics at the edge (Vector `log_to_metric`) and from the database
(`postgres_exporter` custom queries). That covers most alerts without touching application code.

| Alert (rule name) | Source today | Needs code to be complete |
|---|---|---|
| API 5xx ratio (`ApiHigh5xxRate`) | Vector counts access-log status codes (`agora_http_requests_total`) | optional: app `/metrics` with route-template labels |
| Auth failure spike (`AuthFailureSpike`) | 401/403 from the same counter | log a structured `auth.failure` (reason class, no token, no IP) in `core/auth.py`; ship Keycloak `LOGIN_ERROR` (`KeycloakLoginErrorSpike` is inert until then) |
| `tripwire.hit` (`TripwireHit`) | log counter and `tripwire_hits` row count | none |
| Kill switch changed/on (`KillSwitchOn`, `KillSwitchChanged`) | `tripwire_switches` query | export env-var switches (`AGORA_KILL_SWITCHES`) as a gauge; a log line in `set_switch` |
| Outbox dead letters/backlog (`OutboxDeadLetters`, `OutboxBacklog`) | `event_outbox` query | none |
| LLM budget (`LlmSpendOverBudget`, `LlmBudgetExhausted`) | system-scope spend from `agents_usage`; threshold is a placeholder (50 USD) | counter in `BudgetExceeded`; per-scope gauges |
| Payment reconciliation (`PaymentWebhookMismatch`, `PaymentReconciliationMismatch`) | webhook mismatch log counter | the reconciliation job and its gauge (B3) |
| Backup age > 26h (`BackupTooOld`, `BackupMetricMissing`, `BackupJobFailed`, `RestoreDrillOverdue`) | textfile metrics written by `infra/backup/lib.sh` | none |
| Cert expiry (`CertificateExpirySoon/Critical`) | blackbox exporter TLS probe | none |
| Erasure pending (`ErasurePending`) | `referee_sessions` query | none |

Smallest code follow-ups, in order (none done in this lane; `services/agora` is not in its scope): (1) JSON log
formatter with an allow-list of fields and a logger `agora.audit` for staff/money/moderation/key events;
(2) `auth.failure` log line; (3) `/metrics` (prometheus_client) on a port bound to the management interface with
route-template labels and counters for budget refusals and webhook rejections; (4) payment reconciliation job;
(5) env kill-switch gauge.

## 4. Log shipping and redaction (`infra/monitoring/vector/`)
- `agent.yaml` (on each production host): reads container logs and selected journald units, redacts, derives metrics,
  ships over mutual TLS with a disk buffer. Redacted: `Authorization`/cookie/webhook-secret values, bearer tokens, JWTs,
  `agt_`/`agk_`/`whsec_`/`sk_live_`-style secrets, query strings, e-mail addresses, IPv4 and IPv6 addresses. Caddy JSON
  access logs are reduced to status, method and duration (client address and headers dropped).
- `aggregator.yaml` (telemetry host): re-applies redaction (defence in depth), sends app/proxy logs to Loki and security
  events to an object-lock bucket.
- Known weakness: regex redaction is best effort. The real control is not logging sensitive values in the first place
  (the access log has none); treat the redactor as a safety net and add a CI test of the VRL with `vector test`.
- Caddy needs `log { format json }` (without client IP, or with it dropped by the agent) and `servers { metrics }`.
  The Caddyfile is outside this lane; listed in NEEDS_HUMAN.

## 5. Retention
| Store | Retention | Mechanism |
|---|---|---|
| App and proxy logs (API, worker, Keycloak, Caddy, nginx) | **14 days** (OPSEC P1-2) | `infra/monitoring/loki/loki.yaml` `retention_period: 336h`; Docker json-file driver on hosts limited to a few MB (`max-size`, `max-file`) so the host copy is short too |
| Host auth logs (sshd, sudo) | 14 days in Loki | same |
| Prometheus metrics | 30 days (default `--storage.tsdb.retention.time=30d`) | counters and gauges only, no personal data |
| Security event store | 400 days, then lifecycle-expire | S3-compatible bucket with Object Lock in compliance mode; the shipper identity has `PutObject` only (cannot delete, cannot shorten retention); separate cloud account from production |
| Keycloak events | 30 days in Keycloak (`eventsExpiration` 2592000 s) | realm setting; ship `LOGIN_ERROR`/`REGISTER` counts only |
| Database audit tables | per module policy (HARDENING_PLAN A11: 1 year for money, moderation, key changes, staff actions) | mirrored to the event store |

Lawful-access exposure: nothing in the 14-day store identifies a person by IP, and the event store holds ids and
event types, not content. A privacy lawyer must confirm the periods (NEEDS_HUMAN).

## 6. Append-only security event store
Definition: write-once, long retention, readable by the security owner, writable by the pipeline, **not deletable by
either production admins or the pipeline**. Contents (to be produced by the `agora.audit` logger, item 1 above):
`tripwire.*`, `payments.*` state changes, escrow decisions and the two approvers, moderation actions, key changes
(vault key replaced, workspace key events), role grants, kill-switch flips, admin logins, dual-control export approvals,
backup and restore-drill results. Each line: UTC time, actor id (opaque), action, object id, outcome; no free text from
users. Optional integrity: hash-chain the lines per day and publish the day's head hash to a second location (the
local seal chain in `seal` is a model for this).

## 7. Validation done and not done
- Done: YAML parses for every file under `infra/monitoring/`; alert rules have `alert`, `expr`, `labels`,
  `annotations`, balanced brackets, severity in {page, ticket}.
- Not done: `promtool check rules/config`, `vector validate`, `vector test` of the VRL, `loki -verify-config`, any scrape.
  The postgres_exporter queries assume current column names and were not run against Postgres.

# Credentials: which service holds which secret

Derived from `grep AGORA_ services/agora` (core/config.py plus module-local `os.environ` reads) and
`infra/docker-compose.yml`. Principle: the public API holds only what it needs to answer requests; money, hosting,
mesh-admin, signing and execution credentials belong to separate worker services on separate networks.

## Services and networks

| Service | Networks | Env sources |
|---|---|---|
| `api` | edge, app, data | `x-agora-base`, `x-agora-bridges`, Jitsi app id/secret, `env/api.env`, `env/api-transitional.env` |
| `worker` (all periodic jobs; with split workers on: `AGORA_WORKER_EXCLUDE=@payments,@workspace,@exec`) | app, data | `x-agora-base`, `x-agora-bridges`, `env/worker.env`, `env/worker-transitional.env` |
| `migrate` (one-shot) | data | `AGORA_DATABASE_URL` only |
| `payments-worker` (`--only @payments`: `payments.*`, `escrow.*`, `fieldverdict.*`), `workspace-worker` (`--only @workspace`: `workspaces.*`), `exec-worker` (`--only @exec`: `neutralground.*`) (profile `split-workers`, off by default) | app+data / app+data / data+exec | `x-agora-base` + own `env/<name>.env` |
| `web` | edge | public URLs only |

Networks: `edge` (Caddy and what it proxies), `app` (service-to-service), `data` (internal: Postgres, Redis; no route
out), `exec` (internal: sandboxed execution, no internet). The Docker socket is not mounted in any service; the
exec-worker takes `DOCKER_HOST` pointing at a daemon or socket proxy a human provisions (docs/NEEDS_HUMAN.md).

## Variable map

| Variable(s) | Needed by | Why |
|---|---|---|
| `AGORA_ENV`, `AGORA_DEV_AUTH`, `AGORA_DATABASE_URL`, `AGORA_REDIS_URL`, `AGORA_PUBLIC_BASE_URL`, `AGORA_OIDC_*` | api, worker, split workers (migrate: DB URL only) | settings load, auth, DB |
| `AGORA_SECRETS_KEY` | api, worker, split workers | Fernet key: decrypts tokens at rest (core/crypto.py) |
| `AGORA_INTERNAL_WEBHOOK_SECRET` | api, worker | webhook auth, derived-key fallbacks |
| `AGORA_ALLOW_FAKE_PROVIDERS`, `AGORA_EMBEDDING_*` | api, worker | production start check, embeddings |
| `AGORA_ZULIP_URL`, `_BOT_EMAIL`, `_BOT_API_KEY`, `_ADMIN_*`, `_WEBHOOK_*`, `AGORA_ZULIP_RELAY_SECRET` | api, worker | chat bridge (inbound webhooks in api; bot ticks and account provisioning retries in worker) |
| `AGORA_MASTODON_URL`, `_ADMIN_TOKEN`, `_OAUTH_*`, `_WEBHOOK_SECRET`, `AGORA_FEED_LINK_DONE_URL` | api, worker | feed bridge, account linking |
| `AGORA_ANTHROPIC_API_KEY`, `AGORA_LLM_*` | api, worker | LLM calls (api routes and bot jobs). Follow-up: front it with an LLM gateway so no service holds the vendor key. |
| `AGORA_JITSI_BASE_URL` | api | base of signed join URLs |
| `AGORA_JITSI_APP_ID`, `AGORA_JITSI_APP_SECRET` (+ optional `AGORA_JITSI_XMPP_DOMAIN`, `AGORA_JITSI_TOKEN_MINUTES`) | api (mint), jitsi-prosody/web (verify) | room JWTs (`core/meetings.py`); the worker only posts token-free Agora links and needs no Jitsi secret |
| `AGORA_WEB_URL` (optional) | api, worker | base of the token-free `/meet/{kind}/{ref}` links (default: api.<domain> -> app.<domain>) |
| `AGORA_WORKER_JOBS`, `AGORA_WORKER_EXCLUDE` | worker, split workers | job filter (same as `--only`/`--exclude`) |
| `AGORA_PAYMENTS_*`, `AGORA_ESCROW_*` (Stripe, BTCPay, Bitcoin RPC) | api (transitional), worker (transitional), payments-worker | checkout/escrow routes call providers; `payments.run_daily`, `escrow.tick` jobs |
| `AGORA_HOUSEEXAM_MASTER_KEY`, `AGORA_FIELDVERDICT_MASTER_KEY` | api, worker (jobs `houseexam.run_due`, `verdict.collect_due`), payments-worker | encryption of exam/verdict material at rest; `fieldverdict.retire_due` job |
| `AGORA_WORKSPACE_S3_*`, `AGORA_HEADSCALE_*`, `AGORA_MESH_*`, `AGORA_WORKSPACES_*` (incl. `_VULTR_API_KEY`) | api (transitional), worker (transitional), workspace-worker | workspace routes; `workspaces.tick` creates/destroys servers |
| `AGORA_NEUTRALGROUND_*`, `AGORA_TA_*`, `AGORA_SCORE_*`, `AGORA_REFEREE_*`, `DOCKER_HOST` | exec-worker (api/worker only the provider selectors, transitional) | sealed rooms and analysis containers |
| `AGORA_PUBLISHING_REAL`, `AGORA_ZENODO_*`, `AGORA_CROSSREF_*` | api, worker (transitional) | deposit routes, reminders |
| `AGORA_SEAL_SERVER_KEY`, `AGORA_PASSPORT_*` | api (transitional) | signing happens in request handlers today |
| `AGORA_SKILL_SIGNING_KEY` (with the public `AGORA_SKILL_PUBLIC_KEYS`), `AGORA_OUTSIDEEAR_KEY` | api, worker (`x-agora-bridges`, from `infra/.env`) | countersigning published skills; Outside Ear text at rest. Checked at start only while the feature is on (core/modulekeys.py) |
| `AGORA_APNS_*`, `AGORA_FCM_SERVICE_ACCOUNT` | worker (not wired in compose yet) | push delivery via `notifications.process_outbox` |
| `AGORA_FTLABS_*`, `AGORA_FLAG_*`, `AGORA_INTEGRATIONS_LIVE`, `AGORA_ROSETTA_SEARCH`, `AGORA_SEAL_TSA_URL`, `_OTS_CALENDARS`, `_TIMESTAMP_NETWORK` | api, worker | non-secret switches (`env/api.env`, `env/worker.env`) |

Backup credentials: no service in this compose file holds backup or release-signing keys; keep them with the human operator or a dedicated backup job (SUPPLY_CHAIN.md).

## Code follow-ups (not done: they need code changes outside this lane)

1. **Worker job filter. DONE (wave 2).** `python -m agora.worker --only <patterns> --exclude <patterns>` (or
   `AGORA_WORKER_JOBS` / `AGORA_WORKER_EXCLUDE`); patterns are globs (`payments.*`), bare module names (`payments`),
   exact job names, or groups from `agora/jobs.py` `JOB_GROUPS` (`@payments` = `payments.*`, `escrow.*`,
   `fieldverdict.*`; `@workspace` = `workspaces.*`; `@exec` = `neutralground.*`). A filter matching nothing refuses to
   start; `--list` prints the selection. The production start check is feature-aware (`worker.start_problems`,
   `jobs.FEATURE_JOBS`): a worker ignores fake providers of features whose jobs it does not run, and an `--only`
   worker ignores features no job of its own needs (this resolves follow-up 7 for workers; the API still checks
   everything). Compose: the split workers run `--only @<group>`. **To switch over:** enable profile
   `split-workers`, set `AGORA_WORKER_EXCLUDE=@payments,@workspace,@exec` in `.env`, move the keys into the split
   workers' env files, then empty `env/worker-transitional.env`. The default profile keeps the transitional file
   because without the split workers the general worker still runs those jobs. Still in the transitional file for
   the general worker even after the switch: none of the job groups above need it; check `AGORA_SEAL_SERVER_KEY` and
   `AGORA_ZULIP_RELAY_SECRET` (read by `seal` and `notifications`) before deleting the file (unverified whether a job
   path reads them).
2. **Payments in the API.** Routes in `payments` and `escrow` call providers directly (Stripe secret key, BTCPay API key, Bitcoin RPC). Make routes enqueue and let `payments-worker` call providers; keep only webhook-verification secrets in the API. Until then those keys sit in `env/api-transitional.env`.
3. **Workspaces in the API.** `workspaces/router.py`, `own_routes.py` and `storage_routes.py` use S3 keys, the Headscale API key and the Vultr key; move provisioning to `workspace-worker`.
4. **Signing in the API.** `seal`, `passport`, `signedskills`, `outsideear` sign inside request handlers. Move signing to a small internal signer service (or worker queue) holding the keys.
5. **LLM gateway.** `core/llm_anthropic.py` reads the vendor key in-process; point it at an internal gateway URL so the API holds a gateway token, not the vendor key.
6. **Execution via a Docker proxy.** `neutralground/docker_client.py` shells out to `docker`; run it only in `exec-worker`, against a rootless daemon or a socket proxy limited to labelled containers. The API's `AGORA_NEUTRALGROUND_PROVIDER` must stay `fake` or the API must call exec-worker over a queue.
7. **Production start check.** Workers: done (feature-aware, see 1). The API still runs the full check.

## Jitsi (video calls)

Compose now sets `ENABLE_AUTH=1`, `AUTH_TYPE=jwt`, `JWT_APP_ID`/`JWT_APP_SECRET` (from `AGORA_JITSI_APP_*`), `JWT_ACCEPTED_ISSUERS`, `JWT_ACCEPTED_AUDIENCES=jitsi`, `ENABLE_GUESTS=0`, `ENABLE_LOBBY=1`, `ENABLE_RECORDING=0`.

One signer, `services/agora/core/meetings.py` (wave 2): HS256 with `AGORA_JITSI_APP_SECRET`; claims `aud=jitsi`,
`iss=AGORA_JITSI_APP_ID` (default `agora`), `sub=AGORA_JITSI_XMPP_DOMAIN` (default `meet.jitsi`, compose `XMPP_DOMAIN`),
`room` (lowercase), `exp` after `AGORA_JITSI_TOKEN_MINUTES` (default 20, max 120; Over My Shoulder uses 90),
`moderator`, `context.user` = per-room pseudonymous id + pen name (or display name), never email or Agora user id.
Rooms are 128-bit random (`new_room`) or an HMAC of (kind, ref) under the server secret (`room_for_ref`).
No token is ever stored or posted: interviews (`requests/service.py`, `Interview.jitsi_url`), Skill Swap and Reading
Group bots post/store the token-free link `{AGORA_WEB_URL}/meet/{kind}/{ref}`; the web page there must call
`GET /v1/meet/{kind}/{ref}` (module `meet`, human members only, `Cache-Control: no-store`), which checks membership
through the owning module's resolver and returns a fresh signed URL for that viewer. Over My Shoulder signs in its own
session route through the same signer.

Still open:
- The web page `web/.../meet/[kind]/[ref]` does not exist yet (web lane): it should fetch the route above and redirect.
- `paperrooms/scheduler.py` (~98) still builds bare journal-club room URLs (stored in `PaperSession.jitsi_url`, posted
  to chat, put in notification data); same fix: register a `paperroom` resolver and post `meetings.agora_link`.
- Old `Interview.jitsi_url` rows hold bare URLs; they no longer open. A data migration could rewrite them to
  `meetings.agora_link("interview", id)`.
- Zulip's own call button (`JITSI_SERVER_URL` in `infra/zulip/settings.snippet.py`) creates unsigned rooms: disable the realm video-call provider or replace it with an Agora link.

Not set: end-to-end encryption by default. The `docker-jitsi-meet` env var for it was not confirmed; use a `custom-config.js` in the web container (`/config`) after checking the Jitsi handbook (docs/NEEDS_HUMAN.md).
Zulip notifications: `SETTING_PUSH_NOTIFICATION_REDACT_CONTENT=True` (compose) and org setting `message_content_allowed_in_email_notifications=false` (`engine-brand/scripts/zulip_apply.py`; API property name unverified against a 12.x server).

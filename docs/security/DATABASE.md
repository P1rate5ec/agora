# Database identities and row-level security

Status: 2026-12-06, design plus `infra/postgres/roles.sql`. **Never run**; no Postgres was available to execute it.
It is idempotent by design and ends with sanity queries that return nothing when healthy. Table names come from
`services/agora/**/models.py`; the grants must be re-checked against the code before use.

## 1. Roles (one per service identity; no shared password, no superuser)
| Role | Used by | Can | Cannot |
|---|---|---|---|
| `agora_migrate` | one-shot `migrate` (Alembic) | owns all tables, DDL | used by nothing else; connection limit 2 |
| `agora_api` | `api` | SELECT/INSERT/UPDATE/DELETE on app tables | DDL; UPDATE/DELETE/TRUNCATE on append-only evidence tables; statement timeout 30 s |
| `agora_worker` | `worker` | DML on app and sealed tables; money and workspace tables only through the TRANSITIONAL block | append-only tables' UPDATE/DELETE |
| `agora_payments` | `payments-worker` (split) | DML on `payments_*`, `escrow_*`; SELECT on `users`, `groups`, `group_members`; outbox | app and sealed tables |
| `agora_workspace` | `workspace-worker` (split) | DML on `workspaces_*`; same read set | money, app, sealed tables |
| `agora_analytics` | analysts/BI | SELECT on schema `analytics` views only | any base table; 30 s statement timeout |
| `agora_backup` | backup unit | `pg_read_all_data` | writes |
All are `NOINHERIT NOSUPERUSER NOBYPASSRLS`. Append-only list (UPDATE/DELETE/TRUNCATE revoked for service roles):
`payments_ledger_entries`, `escrow_events`, `referee_audit`, `vault_access_log`, `tripwire_hits`, `byoagent_audit`,
`workspaces_events`, `seal_chain`, `event_log`. Verify each against the code: a table the service updates must come off
the list or its job breaks (this is the main risk of applying the file blind).
Honest limit: while the single `api` still runs payments and workspace routes (CREDENTIALS.md "transitional"), `agora_api`
holds DML on those tables, so splitting identities only pays off once routes move to the split workers.
Monitoring role (for `postgres_exporter`, `infra/monitoring/postgres-exporter/queries.yaml`): create `agora_monitor` with
`GRANT SELECT` on only `event_outbox`, `tripwire_switches`, `tripwire_hits`, `agents_usage`, `referee_sessions`
(not added to roles.sql yet; it needs the same treatment).
Compose wiring (not done, `docker-compose.yml` is outside this lane): `AGORA_DATABASE_URL` per service from its own env
file with its own role; `migrate` gets `agora_migrate`.

## 2. Row-level security design for high-value tables
Goal: defence in depth against the IDOR class (HARDENING_PLAN C1), so a missing check in one handler does not expose
another user's vault entry or escrow deal. RLS is not a replacement for authorization in code.

Mechanism: the API sets two transaction-local settings at the start of each request's transaction, from the verified
principal, in `get_db`: `SELECT set_config('app.user_id', :uid, true), set_config('app.roles', :roles, true)`. `true`
makes them transaction-local so pooled connections cannot leak identity across requests. Policies read
`current_setting('app.user_id', true)` (missing value = NULL = no rows). Tables get `ENABLE` and `FORCE ROW LEVEL SECURITY`;
the table owner `agora_migrate` is not used at run time, so FORCE only guards against mistakes. Workers and system jobs
use their own roles, which get explicit `USING (true)` policies for the tables they legitimately process, so a worker
bug is bounded by table grants rather than row policies. Requires a core change (`core/db.py`, not in this lane).

| Table | Policy sketch (SELECT/UPDATE/DELETE `USING`, INSERT `WITH CHECK`) |
|---|---|
| `vault_keys` | `user_id = app.user_id` for write; SELECT also for any authenticated user, public keys only (the server distributes them, SEC-013) |
| `vault_entries` | `owner_id = app.user_id` or exists share row (`vault_shares.recipient_id = app.user_id` and not revoked) for SELECT; `owner_id = app.user_id` for write |
| `vault_shares` | `owner_id = app.user_id or recipient_id = app.user_id` |
| `vault_access_log` | INSERT any authenticated; SELECT `user_id = app.user_id`; no UPDATE/DELETE |
| `securemsg_devices` | `user_id = app.user_id` write; SELECT by authenticated users that hold a connection to the user (key lookup) |
| `securemsg_messages` | INSERT `sender_user_id = app.user_id`; no direct SELECT for clients except via deliveries |
| `securemsg_deliveries` | `recipient_user_id = app.user_id` for SELECT/DELETE (the ack deletes) |
| `securemsg_key_owners`, `securemsg_challenges` | `user_id = app.user_id`; the uniqueness check on a key runs in a SECURITY DEFINER function |
| `securemsg_key_events` | INSERT `user_id = app.user_id`; SELECT as `securemsg_devices`; no UPDATE/DELETE except erasure |
| `securemsg_groups`, `securemsg_group_members` | members of the conversation (SECURITY DEFINER helper) |
| `referee_sessions`, `referee_secrets` | parties only (session party ids from the row); `referee_secrets` never SELECT-able by the API role outside the session run path; the executor path uses a SECURITY DEFINER function that checks both approvals |
| `escrow_deals`, `escrow_milestones`, `escrow_disputes` | `buyer_id/seller_id = app.user_id` or buyer group membership (via a SECURITY DEFINER `is_group_member(uid, gid)` helper) or mediator assignment; staff role `app.roles ~ 'admin'` only with an explicit second-approver column populated (SEC-006 dual control mirrored in SQL) |
| `escrow_events` | SELECT as deals; INSERT by the writer; no UPDATE/DELETE |
| `payments_wallets`, `payments_ledger_entries` | `wallet owner or member` for SELECT; INSERT only by `agora_payments` / transitional api; no UPDATE/DELETE |

Rollout order: vault and securemsg first (they have a clear single owner column), then referee, then escrow and
payments (group membership and staff dual control make them the most complex). For each: write the policy, add a test
that runs two connections with different `app.user_id` against Postgres (not SQLite: SQLite has no RLS, so the repo's
fast test suite cannot prove this; use a CI Postgres service), run the whole per-module authorization test (A9) under RLS,
then enable `FORCE`. Performance: policies use indexed columns that already exist (`owner_id`, `user_id`, `recipient_id`);
measure the group-membership helper.
Unverified: none of these policies exists as SQL yet; this is a design.

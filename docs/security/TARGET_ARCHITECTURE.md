# Target architecture: zones, management plane, and the path from one compose host

Status: 2026-12-06. **A design.** Nothing in it has been built on, or run against, real servers; there are no real
hostnames, addresses or secrets in it or in the files it points to. It extends EXECUTION_ISOLATION.md (execution
zone), KEYS_AND_ERASURE.md (key zone), CREDENTIALS.md (per-service secrets), DECEPTION.md (deception zone),
MONITORING.md and BACKUP_AND_RESTORE.md. The external verdict's own wording is not in the repo; the "non-negotiable
properties" in section 7 are my reading of it plus the lane brief, to be corrected against the verdict text.

## 1. Zones
```
                    internet
                       |
 [EDGE]  Caddy + engine-edge (+ CDN/WAF later). Terminates TLS. Only 80/443 (and Jitsi media UDP) are public.
   |       Internal webhooks and Keycloak /admin are not routable from here (SEC-017, SEC-026).
   v
 [APP]   api, web, Keycloak, Zulip, Mastodon, Jitsi, MinIO, worker(s). No inbound from internet except via EDGE.
   |       Each service has its own DB identity, Redis ACL user and secret file (CREDENTIALS.md, DATABASE.md).
   v
 [PRIVATE DATA]  Postgres (agora, chat, feed), Redis. Own host(s). No route out. TLS + disk encryption.
   ^
   |  signed job specs only (no DB creds, no app secrets)
 [JOB BROKER]  queue between API and execution; workers PULL; specs signed by the API key, verified by workers.
   |
   v
 [EXECUTION]  separate host(s) or microVM fleet: gVisor first, Firecracker/Kata later; no inbound internet; mTLS to broker;
   |           no DB credentials; staged inputs on tmpfs/encrypted per-job volume. (EXECUTION_ISOLATION.md.)
   v
 [DUAL-CONTROL EXPORT GATE]  egress gateway on the execution side releases an artifact only with both groups'
                             signatures over that exact hash. The API no longer serves the bytes itself.

 [KEY ZONE]  Vault/OpenBao transit or cloud KMS: per-record keys, non-exportable. Own host/account, own admins.
 [TELEMETRY] Vector aggregator, Loki (14 d), Prometheus, Alertmanager; append-only security event store (object lock).
 [BACKUP]    restic rest-server --append-only (or object-lock bucket), separate provider account; offline age keys.
 [CI/CD]     builds and signs images; deploys with short-lived OIDC identity; no standing prod credentials.
 [DECEPTION] honeypot host: separate provider account, no mesh membership, no real credentials. (DECEPTION.md.)
 [MANAGEMENT PLANE]  see section 2; the only way to administer anything above.
```
Zone-to-zone rules are default deny (section 3). "Separate host" means a separate machine and, for the zones that
guard each other (production vs backup vs telemetry vs key zone), a **separate provider account/project with separate
credentials and different human owners**, so one stolen cloud login does not open all of them.

## 2. Management plane
- **Private admin network**: Headscale/WireGuard (the repo already runs Headscale for workspaces, `infra/headscale/`;
  use a **different** control server and tailnet for staff, never the member-workspace mesh). Admin nodes are tagged;
  ACL: staff devices -> `tcp/22`, exporter ports, Keycloak admin, Prometheus/Grafana, backup admin port; nothing else.
- **No public admin UIs**: Keycloak `/admin`, MinIO console, Grafana, Prometheus, Alertmanager, rest-server admin,
  Headscale API, Docker, Postgres are reachable only over the management network. (Compose already does not publish
  MinIO's console; Caddy still proxies `id.` entirely, so `/admin` and `/realms/master` must be blocked: not done.)
- **SSH**: certificates from a small CA (step-ca or Vault SSH engine), principals per role, 8-hour validity, issued
  after a passkey login; host certificates so there is no trust-on-first-use; password auth and root login off;
  session logging shipped to the security event store. No long-lived personal keys in `authorized_keys`.
- **Passkeys/WebAuthn everywhere a human logs in**: Keycloak staff roles now require WebAuthn or TOTP
  (`infra/keycloak/agora-realm.json`, flow `agora-browser`; untested against a running Keycloak); the CA, the cloud
  console, the git host and the secret manager use hardware keys.
- **Just-in-time privilege**: no standing admin. Elevation is a request that two people approve, valid for 1 hour,
  logged: Vault dynamic DB credentials (`agora_*` roles above with TTL), cloud roles assumed with a time limit, `sudo`
  only after a fresh passkey. Break-glass: sealed offline credentials, alarm on use (`KillSwitchOn`-style alert).
- **Dual control** for irreversible actions: money outcomes and export release already want two approvers in code
  (SEC-006, execution export gate); the same rule for kill-switch lifting, key replacement, and prod data access.
- **Admin application roles**: `admin`/`moderator` cannot be reached without the second factor (realm flow) and use a
  short-lived token client (`agora-admin`, 2 min access tokens). The API should additionally require `azp=agora-admin`
  and an `acr`/`amr` showing MFA for `require_admin` routes (follow-up, `core/auth.py` is outside this lane).

## 3. Default-deny service firewall
Three layers, all default deny: (1) provider firewall/security groups per zone; (2) host firewall (nftables) with
an explicit allow list; (3) Docker/compose networks as today (`edge`, `app`, internal `data` and `exec`).
Allow matrix (everything not listed is dropped; egress too):
| From | To | Ports |
|---|---|---|
| internet | EDGE | 80, 443 (+443/udp), Jitsi JVB UDP |
| EDGE | APP (api, web, keycloak, engines, jitsi-web) | service ports only |
| APP api/worker | PRIVATE DATA | 5432 (own role), 6379 (own ACL user) |
| APP | KEY ZONE | 8200 mTLS (transit encrypt/decrypt), API/worker only |
| APP api | JOB BROKER | enqueue only |
| EXECUTION workers | JOB BROKER | outbound pull, mTLS; **no other egress** |
| APP/DATA hosts | TELEMETRY | Vector 6000/6001 mTLS outbound; Prometheus scrapes inbound from TELEMETRY only |
| APP/DATA hosts | BACKUP | 8000 outbound (writer credential) |
| MGMT network | everything | 22 (cert auth), exporter and admin ports |
| APP (only the bridges/LLM client/payments worker) | internet egress | per-service allow-list through an egress proxy (SSRF policy B8): LLM provider, payment partners, Zulip push; workers on `exec` have none |
Egress control is half of containment: today `app` has internet egress for every service; the proxy is not built.

## 4. Per-service database identities and physical separation
Identities: `infra/postgres/roles.sql`, `DATABASE.md` (api, worker, payments, workspace, migrate, analytics, backup).
Physical separation (target): Postgres on its own host; payments/escrow worker and workspace worker on their own
hosts (they hold Stripe/BTCPay/Vultr/Headscale credentials the public API must not hold); the execution zone on hosts
that share nothing with the DB; the key zone, backup, telemetry, deception hosts each separate. The minimum useful
split for a first real launch is: [edge+app], [data], [execution], [backup+telemetry on a different provider account].

## 5. CI/CD identity
- Build in CI from a pinned, reviewed workflow (actions pinned by SHA; `infra/scripts/pin-actions.sh`); images pinned by
  digest in compose (done for most; Keycloak and MinIO remain tag-only, SUPPLY_CHAIN.md); signed with cosign; the
  production host verifies the signature before running (execution job image, then all).
- Deploy with **no long-lived secret in CI**: GitHub OIDC -> short-lived cloud role / Vault JWT auth, scoped to "pull
  signed image digest X and restart service Y". CI cannot read the database, the key zone or backups, and cannot reach
  the management plane. Production changes need a protected-branch merge with 2 reviewers.
- Secrets are never in the repo or CI logs (gitleaks, B5). Dependency and image scanning in CI (B5).

## 6. Telemetry, backup and deception zones (what is built as config)
Telemetry: `infra/monitoring/` (Prometheus rules, Vector redacting agent/aggregator, Loki 14 d, object-lock event
store). Backup: `infra/backup/` (age + restic append-only, systemd timers, restore drill). Deception: honeytokens and
decoy groups are built in code; the honeypot host is a design (DECEPTION.md). All three live in accounts and hosts
production admins cannot write to.

## 7. The non-negotiable properties: what is in the repo vs what needs servers
| Property | In the repo now | Needs real servers / decisions |
|---|---|---|
| Sealed and unpublished data never readable by internet-facing code | Vault E2EE (client-side); referee/seal use envelope encryption with the key outside the DB (`KeyService`, production refuses `memory`); signed remote executor, digest pin, control plane may not drive Docker in production (EXECUTION_ISOLATION) | Vault/KMS host; separate execution host and microVMs; mTLS; confidential computing (vendor decision); external audit of vault/seal |
| Code execution isolated from the control plane | per-run hardened containers; signed job specs; worker refuses unsigned/expired/replayed; exec-worker on internal `exec` network | execution host, gVisor/Firecracker, broker/queue, egress gateway |
| Dual control for money and exports | exports kill switch and 2-of-2 group signatures in API; two-person rule for escrow is planned (B1) | the execution-side export gate; SQL-level mirror (DATABASE.md RLS) |
| No standing admin; admin needs strong MFA | Keycloak MFA flow for `admin`/`moderator`, `agora-admin` short-lived client (config only); `require_admin`/`require_human` split | management plane (Headscale for staff, SSH CA, JIT via Vault), `core/auth.py` check of `azp`/`acr`, break-glass procedure |
| Per-service credentials, least privilege | credential map (CREDENTIALS.md), split-worker compose profile, `roles.sql` | env files per service wired in compose, secret manager, dynamic DB credentials |
| Default-deny network | compose networks (`data`, `exec` internal), `cap_drop`/`no-new-privileges`; no Docker socket mounted | per-zone firewalls, nftables, egress proxy, the staff Headscale |
| Backups cannot be deleted or read by a production compromise | age-before-restic scripts, append-only rest-server config, object-lock alternative, drill script | the backup host/bucket, offline keys with two custodians, first drill |
| Tamper-resistant evidence and alerts | tripwire events and tables; INCIDENT_PLAYBOOK; alert rules, redacting Vector configs | telemetry host, object-lock bucket, `agora.audit` logger, `/metrics` |
| Keys outside the database; erasure is cryptographic | `KeyService` (memory/local_file/vault_transit), referee erasure, tests | Vault/OpenBao deployment; other modules still use `AGORA_SECRETS_KEY`-style keys (A2) |
| Deception never touches real assets | honeytokens, decoy groups, auto-freeze, no third-party canaries | honeypot host in a separate account, collector route |
| Supply chain: pinned, signed, scanned | digests pinned (except two quay images), pin-actions script | cosign signing + verification, SAST/dependency/secret scanning in CI, Renovate |
| Privacy of operations (logs, IPs) | access log without IP/body; events minimised (core/events.py); IP only as keyed hash in tripwire hits | Caddy log policy, redaction pipeline in production, 14-day retention enforced |

## 8. Phased path from the single-host compose
| Phase | Content | Needs |
|---|---|---|
| 0. Today | One compose host. Plans and configs in this repo. | - |
| 1. Harden the single host (days) | Wire per-service DB roles and env files; Caddy blocks internal webhooks and `/admin`; security headers; disk encryption; host firewall default deny; SSH certs or at least keys+no password; staff Keycloak MFA live; turn on unattended upgrades; `restic` to an off-provider append-only repo with offline age keys; first restore drill; Vector agent shipping to a small telemetry VPS; alerts to a phone. | one extra small VPS (backup+telemetry, other provider), domains, two custodians |
| 2. Split data and execution (weeks) | Postgres to its own host; execution worker to a separate host with `AGORA_ROLE=executor`, mTLS, signed jobs (code exists); Vault for per-record keys; staff Headscale; JIT DB credentials. | 2-3 hosts, Vault/OpenBao ops, cert authority |
| 3. Zones and automation (a quarter) | Terraform/Ansible for every zone; egress proxy; broker queue with pull workers; payments and workspace workers on their own hosts; CI OIDC deploy with signed images; honeypot host. | IaC time, provider accounts per zone |
| 4. Hardened execution and audit (ongoing) | gVisor then microVMs; export gate; attested confidential VMs; RLS rollout; external audit and pen test (HARDENING_PLAN B2, B9, C4); WAL archiving for 15-minute RPO. | audit budget, vendor decisions |
Each phase ends with a drill: restore from backup, rotate one credential end to end, trip a honeytoken and see the page.

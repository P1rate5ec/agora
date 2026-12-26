# Runbook

## Live-local test harness (phase 1)
`make live-local` starts real services in throwaway containers on this machine (Postgres with pgvector, Redis), checks the
Alembic migrations against the models, runs every backend test folder on Postgres, runs one worker pass, then deletes
everything. `make live-local-up` / `make live-local-down` keep the stack running between runs. Needs Docker and the
services venv. Nothing is exposed beyond 127.0.0.1. This is not a deployment.

**Chat engine single sign-on in the harness** (verified live 2026-12-06, docker-zulip 11.6, Keycloak 26.8.2): the
harness Zulip has `GenericOpenIdConnectBackend` on (button label "Agora") next to `EmailAuthBackend` (bootstrap
owner/admin only). Its name is `chat.localhost` (= `chat.${AGORA_DOMAIN}` with the harness `AGORA_DOMAIN=localhost`), so
the realm's `zulip` client redirect `https://chat.localhost/complete/oidc/` needs no harness-only entry; the edge on
`localhost:58100` sends `Host: chat.localhost`, and `SOCIAL_AUTH_REDIRECT_IS_HTTPS` keeps the redirect https. Keycloak is
split like the feed engine: `oidc_url` is `http://keycloak:8080/realms/agora` (discovery from inside Docker) while
`SETTING_SOCIAL_AUTH_OIDC_AUTHORIZATION_URL` / `_ID_TOKEN_ISSUER` are the browser's `http://localhost:58080/...` and
token/userinfo/JWKS the in-network URLs. `PROXY_ALLOW_RANGES=172.16.0.0/12` lets the HARNESS Zulip's outgoing proxy
(Smokescreen) reach Keycloak on the Docker network. Production/test server allow only Caddy's fixed address and port
(`CONFIG_http_proxy__allow_addresses=${AGORA_CADDY_IP}:443`, third-pass audit N21). Test: `tests/live/test_chat_sso_live.py` (Agora provisions the chat user, the
scripted browser signs in through "Agora" -> Keycloak -> `/complete/oidc/`, `GET /json/users/me` with only the session
cookie returns that user). Policy for a Keycloak user without a pre-created chat user: `auto_signup: False` plus the
organization's `invite_required` (on in the harness organization) -> Zulip shows "You need an invitation to join this
organization" and creates nothing, also via "Sign up with Agora". Production must keep `invite_required` on (check it in
the organization settings) or any Keycloak user could open a chat account. Recreate only the chat engine after a change:
`docker compose -p agora-live-local -f infra/live-local/compose.yml up -d --force-recreate zulip zulip-edge`, wait for
`/api/v1/server_settings`, rerun `infra/live-local/zulip/bootstrap.sh`.

**Web app against the real API** (`scripts/live_web.sh`, verified 2026-12-06: 16/16 steps). Needs the live-local stack
up (`scripts/live_local.sh up`), the services venv and `web/node_modules`. `scripts/live_web.sh` (= `up` then `e2e`):
fresh database `agora_weblive` migrated to head; chat and feed engine bootstrap outputs; a feed-engine OAuth app whose
redirect is this API's `/v1/account/feed/callback`; the `agora-web` Keycloak client also accepts `http://localhost:58500`;
test members `weblive-ada` / `weblive-bea` (password `weblive-test-only-1`); the API from this checkout as container
`agora-weblive-api` (image `agora-api:dev`, source mounted read-only) on `localhost:58510` with Keycloak tokens, the real
engines and CORS; the web app built and started on `localhost:58500` with mock mode and dev auth off and OIDC to
Keycloak. `e2e` runs `web/e2e/mvp.live.mjs` (Playwright, Chromium; skipped without its env vars): sign-in + age check,
onboarding, matching suggestion, connect request sent and accepted, the intro DM link and the group channel link opened
in the chat app through SSO, group creation, "Connect your feed" (feed engine SSO + OAuth consent), a post from Home seen
by the other member, notifications. It prints PASS/FAIL per step, exits with the number of failures, fails a step whose
Agora screen names an engine, and writes screenshots (deviceScaleFactor 2) to `/tmp/agora-weblive/shots`
(`LIVE_WEB_SHOTS`). Other commands: `reset` (fresh database under the running API; run before repeating `e2e`), `up`,
`e2e`, `down` (removes the API container and stops the web server; the stack stays). `LIVE_WEB_DEV=1 scripts/live_web.sh up`
runs `next dev` instead of a production build. Ports: `LIVE_WEB_PORT` (58500), `LIVE_WEB_API_PORT` (58510).
Harness notes: the browser-facing engine names are `https://chat.localhost` / `https://social.localhost`; the e2e maps
them to the edges with Playwright routes (a manual browser needs the same mapping) and works around LIVE-056. Keycloak
users and their chat/feed accounts persist between runs, so each run adds another intro message and group channel in the
chat app (names carry a per-run tag). The engines' own pages still say Zulip/Mastodon (LIVE-055).

Everything below is a plan from static config: the stack was validated with `docker compose config` only. Nothing has
been started, pulled or deployed, so every step is untested until someone runs it. Expect fixes on first bring-up.

## Prerequisites
A Linux host with Docker (Compose v2), 8 GB RAM minimum for the full stack, a domain with wildcard or per-subdomain DNS
(the bare domain and `www. app. api. id. chat. social. meet. media.` -> host), ports 80, 443, and UDP 10000 open, and SMTP credentials.
See `docs/NEEDS_HUMAN.md`.

## Bring-up order
```
cd infra
./scripts/gen-secrets.sh          # writes .env and env/*.env (chmod 600) with random secrets, adds new settings on a rerun (per-service secrets: docs/security/CREDENTIALS.md); then edit DOMAIN, SMTP_*, ACME_EMAIL
make -C .. compose-config         # static check
docker compose --profile core --profile proxy up -d      # 1. Agora DB/Redis/API/web + Caddy
docker compose --profile id up -d                         # 2. Keycloak (imports realm agora)
docker compose --profile media up -d                      # 3. MinIO
docker compose --profile video up -d                      # 4. Jitsi
docker compose --profile chat up -d                       # 5. Zulip
docker compose --profile social up -d                     # 6. Mastodon
```
Profiles can run alone: e.g. `--profile core` for the API with no identity provider (use `AGORA_DEV_AUTH=true` only in dev).
The `web` service needs `../web/Dockerfile` (owned by the web app).

## First-run steps
1. **Keycloak** (`https://id.DOMAIN`): log in with `KC_ADMIN_*`, check realm `agora`, set real ORCID/Google/Apple client
   ids in `.env` and recreate the container (IdP values are only imported on the first import; otherwise edit them in the console). Test email verification.
2. **MinIO**: console on `minio:9001` (not published; use `docker compose exec` or an SSH tunnel). Create buckets
   `mastodon-media`, `zulip-uploads`, `zulip-avatars`, an app access key (`MINIO_APP_ACCESS_KEY/SECRET_KEY`), and an anonymous-download policy only on the paths that must be public.
3. **Zulip**: create the realm: `docker compose exec -u zulip zulip /home/zulip/deployments/current/manage.py generate_realm_creation_link`, then follow `infra/zulip/README.md` (OIDC snippet, DM policy, bridge bot, outgoing webhook, Jitsi).
4. **Mastodon**: follow `infra/mastodon/README.md` (VAPID, `db:setup`, admin account, registrations closed, webhook, admin token).
5. Put the bridge credentials into `.env` (`ZULIP_BOT_*`, `MASTODON_ADMIN_TOKEN`) and `docker compose up -d api`.
6. The first admin (Agora is invite-only by default, see "Letting people in"): create the user in Keycloak, sign in once
   and set up the authenticator app, then give it the realm role `admin` and sign in again on `app.DOMAIN` (staff without
   a second step are refused, so the app comes first). Staff need no invite.
7. Smoke test: as that admin make an invite link (`/waitlist-staff`), open it in a private window, register, and confirm
   the account module created the chat and feed users.

## Letting people in
Who may become a member is decided by the API at the one-time sign-up check (`services/agora/modules/account/admission.py`).
Nothing here ever locks out a member who is already in.

| Setting (`infra/.env`) | Effect |
|---|---|
| `AGORA_ADMISSION_MODE=invite` | default in production: a new person needs a working invite. A misspelt value also means `invite` |
| `AGORA_ADMISSION_MODE=open` | anyone who signs in may join |
| `AGORA_ADMISSION_MODE=paused` | nobody new. Invites are not used up meanwhile |
| `AGORA_MEMBER_LIMIT=50` | at most 50 members (staff, switched-off and banned accounts count, deleted ones do not). Empty or 0: no limit. Not a number: nobody new until fixed |

Apply a change with `docker compose up -d api worker`. Check: `curl https://api.DOMAIN/v1/account/admission` answers `open`,
`invite_only`, `paused` or `full`; `/waitlist-staff` shows the mode, the count, the places left and any wrong setting.

- **Stop at once, without a deploy**: the "New members" switch (`signups`) on `/operations` (Safety). It also holds
  invite e-mails that are waiting. Switch it off to go on.
- **Invite from the waitlist**: `/waitlist-staff`, admins only. Choose a field or all, a number, a reason; "See who gets
  one" shows the count first; then send. Those who confirmed first go first. The worker sends them, within minutes, only
  to confirmed addresses, each with its unsubscribe link. Nothing is sent while the sender or relay settings are
  incomplete, or while Agora is paused or full: the page says which. Invites work once, for `AGORA_WAITLIST_INVITE_DAYS` (14).
- **Invite someone who is not on the waitlist**: "Make a link instead" on the same page. The link is shown once; hand it
  over yourself. Agora stores no address and sends nothing.
- **Lost or expired**: "Send again" makes a new code and ends the old one. "Withdraw" ends an unused invite.
- **More invites than places**: allowed (not everyone comes), the page warns. Latecomers see "full" and keep their invite.
- **Staff** (Keycloak role `admin` or `moderator` with two-step sign-in) need no invite and pass a limit or pause.
- **"My invite does not work"**: a used, expired, withdrawn and mistyped code give the same answer on purpose. Look the
  invite up on `/waitlist-staff` and send it again.
- **The sign-in server**: registration there stays on and gives no access by itself. For a hard stop, see
  `infra/keycloak/README.md` "Registration and invites".
- **Terms and Privacy policy**: a new member must accept them (always in production). When the lawyer changes either page,
  change its "updated" date and `CURRENT` in `services/agora/modules/account/terms.py` together (a web test fails
  otherwise); every member is then asked once, by a notice that blocks nothing.
- **Test server**: `deploy/test-server/setup.sh` writes `AGORA_ADMISSION_MODE=open` and `AGORA_TERMS_REQUIRED=0` so the
  scripted walks can sign up. To try the real door there: `TEST_ADMISSION_MODE=invite` when running it.
- **Rollback**: set the mode to `open`. The migration only adds tables, so the previous release runs on the same database.

## Search engines and shared links
Nothing is indexed by default: every page says noindex. `AGORA_WEB_INDEXING=1` in `.env` (then recreate `web`) lets search
engines list the landing, help, privacy, terms and rules pages and turns the sitemap on; all other pages stay noindex.
Shared links show a title, a description and `web/public/share/agora-1200x630.png` either way. After a deploy check
`curl -sI https://app.DOMAIN/ | grep -i x-robots-tag` (present = not indexed) and `curl -sI https://DOMAIN/` (301 to app.).

## Links that open the phone app

Invites to Agora (`/invite#code=...`) and group links (`/join/...`) open in the browser until both sides name each other:

1. **The app** is built with `--dart-define=AGORA_WEB_URL=https://<web address>` (https, no path). That alone switches the
   links on: Android through the `.AgoraLinks` alias (`mobile/android/app/build.gradle.kts`), iOS through
   `ios-testflight/build-ios.sh`, which signs with `Runner/RunnerLinks.entitlements` (the bundle id needs the Associated
   Domains capability; `AGORA_LINKS=0` leaves it out).
2. **The website** gets the app's public ids in `.env`, then recreate `web`: `AGORA_ANDROID_APP_ID`,
   `AGORA_ANDROID_CERT_SHA256` (the certificate that signs what people install: with Play App Signing, the one in Play
   Console > App integrity; several with commas) and `AGORA_IOS_APP_ID` (`<team id>.<bundle id>`).

Check: `curl -si https://<web address>/.well-known/assetlinks.json` and `.../.well-known/apple-app-site-association` answer
200 with `application/json` and no redirect; 404 means an id is missing or malformed. Phones read these files when the app is
installed or updated, Apple through its own cache, so allow a day after a change. The code of an invite stays in the part
after `#`, which is never sent to a server.

## Chats inside Agora

`AGORA_CHAT_EMBED=1` in `.env` opens conversations inside the web app; `0` opens them in their own tab. Two services read
it, so recreate both: `docker compose up -d --force-recreate web engine-edge`. Going back is the same step with `0`.

Check: `curl -sI https://<chat address>/login/` shows `content-security-policy: frame-ancestors https://<web address>` and no
`x-frame-options` when on; `x-frame-options: DENY` when off. Then open a chat as a member, on a computer and on a phone.
The web, chat and sign-in addresses must share one domain (`app.`, `chat.`, `id.`): browsers do not send the chat session to
a frame on another site. After an engine upgrade, check the list in `infra/engine-brand/README.md` "Chats inside Agora".

## Sign-in limits per address
`id.DOMAIN` goes Caddy -> `engine-edge` (nginx, :8083) -> Keycloak. Keycloak locks an account after repeated wrong
passwords; the edge limits how much one address (IPv6: one /64) can send, over all accounts. Budgets and the reasoning
behind each number: `infra/engine-brand/edge/identity.conf.template`. Over a budget the answer is 429 with
`Retry-After: 60` and an Agora page (JSON for apps); the apps keep the session and try again.

| budget | what | per minute | at once |
|---|---|---|---|
| form | sign-in, code and sign-up forms, and any other request with a body | 30 (15 over the longer run) | 120 (600) |
| mail | sign-up and password reset, on top of `form` | 10 | 60 |
| token | code exchange and silent renewal | 120 | 120 |
| page | opening the sign-in pages | 300 | 300 |

- **First deploy**, in this order, or sign-in is down in between: `docker compose up -d engine-edge`, then
  `docker compose up -d --force-recreate caddy`. On the test server rerun `deploy/test-server/setup.sh <domain>` first
  (it regenerates `Caddyfile.test`). Check: `https://id.DOMAIN/realms/agora/.well-known/openid-configuration` answers 200.
- **Change a budget**: edit the template, `scripts/ci_local.sh edge`, then
  `docker compose up -d --force-recreate engine-edge` (chat and feed pages blink for a second; all counters restart).
- **Somebody was refused**: `docker compose logs engine-edge | grep '"edge":"identity"'` shows when and which budget,
  never who. For an event with hundreds of people behind one address, raise `form` and `mail` for that day.
- **403 "Not allowed" on every sign-in page**: `AGORA_CADDY_IP` differs between `caddy` and `engine-edge`; recreate both.
- `AGORA_CADDY_IP` is the only address whose `X-Forwarded-For` is believed. A CDN or load balancer in front of Caddy
  needs Caddy's `trusted_proxies` set for exactly that proxy, or every visitor shares one budget.
- Publish an AAAA record only with IPv6 enabled on the `edge` Docker network: without it all IPv6 visitors arrive with
  one address and share one budget.
- The AI-app endpoints on `api.DOMAIN` (`/token`, `/register`, `/authorize`, `/revoke`) are limited per address by the
  API itself (`services/agora/core/ratelimit.py`, class `auth` in `costclasses.py`), so the edge adds nothing there.

## E-mail: one port rule and a check
Agora's three senders (waitlist, support replies, notifications and staff alerts), Keycloak and the chat engine read the same
`SMTP_HOST`, `SMTP_PORT`, `SMTP_USER` and `SMTP_PASSWORD` from `infra/.env`: port 465 is TLS from the first byte, any other
port must offer STARTTLS. Nothing is sent without TLS. Two exceptions need a hand: the feed engine with port 465 needs
`SMTP_SSL=true` in `mastodon/mastodon.env`, and a realm that was already imported keeps its old setting until it is changed
under Realm settings > Email (`infra/keycloak/README.md`).

After setting or changing it, from the API container:

```bash
python -m agora.ops.mail_check --to <address>   # one test mail per Agora sender; exit code 1 if any fails (waitlist: only with AGORA_WAITLIST_EMAIL=smtp)
```

It does not test Keycloak, the chat engine or the feed engine (send a test from their own consoles). "Sent" means the mail
server accepted it: check that all of them arrived, and not in the spam folder. Staff see whether member e-mail is leaving
under Operations > Delivery. Without a mail server, production keeps member e-mail for three days and retries; it never
counts it as sent. A reply to a signed-out support ticket that failed shows on the ticket with "Send again".

Settings that ship empty or off: `AGORA_NOTIFY_EMAIL_DEFAULT` (e-mail at once for requests, invitations and interviews, for
members who never chose), `AGORA_STAFF_ALERT_EMAILS`, `AGORA_SAFETY_CONTACT_EMAIL`, `AGORA_MAIL_SENDER_NAME` and
`AGORA_MAIL_SENDER_ADDRESS` (who sends the mail, under every notice and digest; the waitlist's pair is used when these are
empty).

### Bounces and complaints
Agora stops writing to an address when the mail server says the mailbox does not exist (answers 5.1.1, 5.1.6, 5.1.10 or
5.2.1), or when the mail provider reports a bounce or a spam complaint. For the second, set `AGORA_MAIL_EVENTS_SECRET` and
point the provider's webhook at `POST https://api.DOMAIN/v1/notifications/mail-events` with the secret in the header
`X-Agora-Mail-Secret` or as the password of HTTP basic auth. Body: `{"type": "bounce" | "complaint", "email": "..."}`, a list
of these, or `{"events": [...]}`; a provider that sends another shape needs a small adapter. After a complaint only security
notices go to the address, after a bounce nothing. The member sees it under Settings > Notifications and can ask Agora to
try again. Only a keyed hash of the address is kept; staff see the number (`suppressed` in mail-health).

## Access logs: 14 days
Caddy rolls its access log at midnight and deletes old files itself. Install the daily host job that covers a stopped
Caddy and files from an older version (it only touches `access*.log*` in the caddy-data volume's `logs` folder):
```
sudo install -m 0644 infra/caddy/systemd/agora-log-cleanup.* /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now agora-log-cleanup.timer
sudo systemctl start agora-log-cleanup.service && journalctl -u agora-log-cleanup -n 3   # "deleted N file(s)"
```
The unit expects the checkout at `/opt/agora` and the volume `agora_caddy-data`; for another name add
`Environment=CADDY_VOLUME=<name>` with `systemctl edit agora-log-cleanup.service`.

## Backups
Small server: `sudo infra/deploy/small-server/backup.sh setup` does all of the below, and `restore.sh` brings a server
back; follow [its README](../infra/deploy/small-server/README.md). The rest of this section is for other set-ups.

`infra/backup/` (design: docs/security/BACKUP_AND_RESTORE.md): pg_dump of the Agora and Keycloak databases (plus the
chat and feed databases when their containers run) -> age -> restic, nightly systemd timers, weekly repository check
with a freshness limit (`BACKUP_MAX_AGE_HOURS`, 26h), failures leave a metric file and a syslog line.
- restic 0.16 (what Ubuntu 24.04 packages) and 0.17+ both work: the first run tells a missing repository from a wrong password with either.
- First run (third-pass audit N19; it used to fail): `backup-postgres.sh` creates the restic repository if it does not
  exist and creates or repairs the read-only role `agora_backup` (LOGIN, INHERIT, `pg_read_all_data`, password from
  `PGPASSFILE`) before dumping. A fresh database volume also gets the role from `infra/postgres/init-agora.sh`.
- Proof without touching real data: `infra/backup/selftest.sh` (throw-away database, local repository, fresh key:
  backup twice, restore drill passes, a drill with a raised bar fails, a wrong repository password fails and writes no
  success metric). Run 2026-12-07 on the build machine: SELFTEST PASSED (Docker, pgvector pg16, restic 0.18.1).
- Restore drill of the real repository: `AGE_IDENTITY_FILE=<offline key> infra/backup/restore-drill.sh` (monthly and
  after any change to the backup scripts). It restores the newest Agora and Keycloak dumps into a scratch container.
- Test server: `sudo infra/deploy/test-server/backup-setup.sh age1<public key>` (or `--generate-key` for a test-only
  key on the VM). It writes /etc/agora/backup.env, pgpass and the restic password, installs and starts the timers,
  runs the first backup and the self-test. Default repository: /var/backups/agora-restic on the VM (protects against
  mistakes, not against losing the VM); set `BACKUP_REPO` for an off-VM repository.
- Volumes: `zulip-data` (settings, secrets, uploads if local), `minio-data`, `caddy-data` (certificates; its access logs are left out).
- Keep `.env` in a password manager: without `SECRET_KEY_BASE`, OTP and encryption keys, a Mastodon restore is unreadable.
  The small server also stores it, encrypted, in every backup.
- Manual fallback: `docker compose exec agora-db pg_dump -U $AGORA_DB_USER -Fc $AGORA_DB_NAME > agora.dump`; Zulip's own
  tooling: https://zulip.readthedocs.io/en/latest/production/export-and-import.html

## Upgrades

**Agora's own database.** `migrate` runs every new Alembic step in one transaction: all of it or nothing. Stop the API and
the worker first (`infra/deploy/small-server/update.sh` does): tables stay locked until the last step is done, so nothing
is built `CONCURRENTLY`. Allow about two minutes per 100,000 members, groups, posts and works on a small server; nearly
all of that is the keyword search indexes, once. The database needs `max_locks_per_transaction=256` (both compose files set
it): a new install locks about 5,500 tables and indexes at once. After an update across many steps, run `ANALYZE` once.

**"row busy" in the API log.** Somebody waited 30 seconds (`AGORA_DB_LOCK_TIMEOUT`, 0 = no limit) for a row another request
holds, or Postgres broke a deadlock. The member sees "Busy right now" and nothing was saved. One now and then is normal; many
in a row mean a transaction that never ends: find it with `SELECT pid, now() - xact_start, state, query FROM pg_stat_activity
WHERE xact_start IS NOT NULL ORDER BY 2 DESC` and end it with `SELECT pg_terminate_backend(<pid>)`. Migrations wait without limit.

Zulip and Mastodon are pinned to exact upstream releases. We run upstream images; if we fork, keep patches minimal and
rebase onto each release tag.
1. Read the release notes (Zulip: docker-zulip releases + zulip release notes; Mastodon: GitHub release, especially "Upgrade notes").
2. Back up (above). 3. Bump the tag in `docker-compose.yml`, `docker compose pull <svc>`.
4. Mastodon: run pre-deploy migrations `SKIP_POST_DEPLOYMENT_MIGRATIONS=true rails db:migrate`, restart, then `rails db:migrate`; never skip more than one minor version. Zulip: the image migrates on start; one version step at a time.
5. Keycloak: back up the DB first; upgrade one minor at a time. 6. Re-verify the image tags marked `[UNVERIFIED]` in the compose file.

### Engine releases: Keycloak 26.8.4, chat 12.7-0, feed 4.7.7
From Keycloak 26.8.2, zulip-server 12.6-0 and Mastodon v4.7.3, all within the same minor series. The feed images carry
the same migration files in both releases, and so do the chat images; Keycloak updates its own database on first start.
No Agora setting is renamed. One engine at a time, in this order: sign-in, chat, feed. Run from `infra/` (small server:
`deploy/small-server/dc` in place of `docker compose`; test server: `/opt/agora/dc`). Each engine is down while it
restarts; while sign-in is down nobody can sign in.

**0. Back up** (besides the nightly backup), with the old compose file still in place. Keep the folder private and
delete it once the upgrade is accepted.
```
umask 077 && mkdir -p ~/pre-upgrade && cp -p .env docker-compose.yml ~/pre-upgrade/
docker compose exec -T agora-db sh -c 'pg_dump -U "$POSTGRES_USER" -Fc keycloak' > ~/pre-upgrade/keycloak.dump
docker compose exec -T zulip-db sh -c 'pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB"' > ~/pre-upgrade/chat.dump
docker compose exec -T mastodon-db sh -c 'pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB"' > ~/pre-upgrade/feed.dump
```
Use your `KC_DB_NAME` if it is not `keycloak`. Run `backup/backup-volumes.sh` for chat and feed uploads and settings.
Then take the new code (compose file and `engine-brand/` together).

**1. Sign-in.** `docker compose pull keycloak && docker compose up -d --no-deps keycloak`, wait for
`docker compose ps keycloak` to say healthy, then sign in once through the app. The realm file is not re-imported into
an existing realm. 26.8.4 applies loopback redirect exceptions only to literal IP addresses (`127.0.0.1`, not
`localhost`) and checks post-logout redirect URIs on every client update; Agora's realm file imports unchanged.

**2. Chat.** `docker compose pull zulip && docker compose up -d --no-deps zulip`. It takes a few minutes to answer.
Then sign in to chat, open a channel and send a message.

**3. Feed.** All three together, never a mix of releases:
`docker compose pull mastodon-web mastodon-sidekiq mastodon-streaming`, then
`docker compose up -d --no-deps mastodon-web mastodon-sidekiq mastodon-streaming`. Then
`docker compose exec mastodon-web bin/rails db:migrate` (nothing to apply between these two releases; safe to run).
Open the feed, post, and see the post appear without reloading.

`docker compose up -d` afterwards brings the edge in step with the new `engine-brand/` files.

**Rolling back one engine.** Stop it, put its old `image:` line(s) back from `~/pre-upgrade/docker-compose.yml`,
restore its database from the dump, and start it. Whatever was written after the backup is lost. Sign-in:
```
docker compose stop keycloak
docker compose exec -T agora-db sh -c 'dropdb -U "$POSTGRES_USER" --force keycloak'
docker compose exec -T agora-db sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --create --exit-on-error' < ~/pre-upgrade/keycloak.dump
docker compose up -d --no-deps keycloak
```
The dump also holds the sign-in rules of that day: run `keycloak/apply_signin.py` again afterwards (it works on both versions).
Chat: the same with `zulip`, `zulip-db`, `zulip` (database) and `chat.dump`. Feed: stop all three services, then
`mastodon-db`, the database named by `POSTGRES_DB` there (`mastodon` here, `zulip` for chat) and
`feed.dump`, and start all three. Uploads stay in place.

### Agora itself: every upgrade
Do the "once" steps below first if this server has not had them (the edge network one replaces the `up` here). From
`infra/`, after pulling the new code:
```
cp -p .env .env.before-upgrade && ./scripts/gen-secrets.sh    # then delete the copy
docker compose --profile all up -d --build
```
`gen-secrets.sh` appends the settings `.env.example` has gained since the server was set up (secrets get a random value)
and prints their names, never their values. It changes no value that is already there and does nothing the second time.
A secret that is present but empty stays empty and is named: set it to `CHANGE_ME` and run the script again to fill it.

### Chats in the phone app (`AGORA_CHAT_JWT_KEY`), once
A server set up before this key existed starts with it empty: the rest of the chat works, the phone app says Chats is not
available, and the chat engine's token sign-in is off. Run `gen-secrets.sh` as above, then recreate both sides together:
`docker compose --profile all up -d --force-recreate api worker zulip`. The key needs 32+ characters; anything shorter
leaves the sign-in off on both sides. Check without printing it: `grep -cE '^AGORA_CHAT_JWT_KEY=.{32,}' .env` says 1.

### Keys for Outside Ear and published skills, before those features are switched on
`AGORA_OUTSIDEEAR_KEY` (encrypts Outside Ear text) and `AGORA_SKILL_SIGNING_KEY` (Agora's signature on published skills)
live in `infra/.env`; compose hands both to the api and the worker. `gen-secrets.sh` writes them, or carries over the
values from `env/api-transitional.env` if they were set there. In production the api and the worker refuse to start while
one of these features is on and its key is missing or malformed. Back both up with the other secrets: text encrypted with
a lost key cannot be read again. On a server where Outside Ear was tried without a key, delete that test data first: a
new key does not open it.

### "Connect your AI" addresses
Compose derives `AGORA_MCP_PUBLIC_URL` (`https://api.<domain>/mcp`, what members paste into their AI app),
`AGORA_OAUTH_ISSUER` (`https://api.<domain>`) and `AGORA_WEB_URL` (`https://app.<domain>`) from `DOMAIN`, and Caddy maps
the short addresses and `/.well-known/agents/<id>/agent-card.json` to the api. Set them in `infra/.env` only when the hosts
differ, together with the matching Caddy routes. With the feature on, check from outside:
`curl -s https://api.<domain>/.well-known/oauth-authorization-server` shows that issuer; with it off, it answers 404.

### Edge network, once
Docker now gives containers on the `edge` network addresses from `172.30.0.128/25` only, so none can take Caddy's fixed
address (`172.30.0.10`), which the api, `engine-edge` and the chat engine trust. A network created before that has to be
recreated once. Plan a minute or two of downtime:
```
docker compose --profile all down        # never with -v: that deletes the data
docker compose --profile all up -d
docker network inspect agora_edge --format '{{range .Containers}}{{.Name}} {{.IPv4Address}}{{println}}{{end}}' | grep caddy
```
The last line must show Caddy at `172.30.0.10`. **Do not rely on a plain `up -d` for this step**: Compose recreates the
network but reconnects the running Caddy with an address from the range (seen with Compose 5.8.1), and then every sign-in
page answers 403 and all visitors count as one address. If that happened: `docker compose up -d --force-recreate caddy`.
With your own `AGORA_EDGE_SUBNET`, also set `AGORA_EDGE_IP_RANGE` to a part of it that does not contain `AGORA_CADDY_IP`;
otherwise Docker refuses to create the network. On the test server use `/opt/agora/dc` in place of `docker compose`.

### Sign-in rules, after every upgrade of a server with its own realm
The realm file is imported once, so its later changes come from a script (the test-server and small-server installers run it):
```
KC_ADMIN_USER=... KC_ADMIN_PASSWORD=... keycloak/apply_signin.py --check    # what differs
KC_ADMIN_USER=... KC_ADMIN_PASSWORD=... keycloak/apply_signin.py
```
Mail has to work first when e-mail confirmation is on: members whose address was never confirmed are asked to confirm it at
their next sign-in. What the rules are: `infra/keycloak/CHANGES-security.md`.

### Browser sign-in only, once
A realm imported earlier keeps its old client settings: apply `infra/keycloak/CHANGES-security.md` "Browser sign-in only"
(test server: rerun `deploy/test-server/security-realm.sh`).

## Before AI is switched on
Without `ANTHROPIC_API_KEY` a stand-in answers and nothing leaves the server. With a key, members' text goes to the provider,
so hosted AI refuses to run (members read "AI is not available here yet") until the operator confirms one of these in `infra/.env`:

- `AGORA_LLM_STANDARD_RETENTION_OK=1`: you read the provider's current commercial terms and accept them for members' text.
  Checked 2026-12-25 for Anthropic: requests and answers are deleted within 30 days, longer when the law requires it or when
  text was flagged for breaking the usage policy (up to 2 years); not used for training without permission. Read them again
  before you set this. Sealed material (for example a paper under review) is still never sent under these terms.
- `AGORA_LLM_ZERO_RETENTION=1`: only with a signed zero-retention agreement. It also allows the features that handle sealed
  material, and keeps the deep tier on a model that such an agreement covers.

The Privacy page (`web/src/content/legal/privacy.ts`, section 5) describes the standard terms. Change it before the provider or
the terms change; `services/agora/modules/account/terms.py` `CURRENT` follows its date.

**Spending.** `AGORA_AI_DAILY_USD` (2) and `AGORA_AI_MONTHLY_USD` (20) are one ceiling for everything Agora spends on AI, all
members, groups and its own jobs together. Admins get a notification at 80% and when it is reached. To change it without a
restart: Staff, Feature queues, AI, "Everything together"; a limit saved there wins over the environment. Set 0 to stop hosted
AI at once. Also set a spending limit in the provider's own console: it is the only one that holds if this server is at fault.

**Try the answers first.** `scripts/ai_eval.py` runs about 100 fixed, invented cases, a third with planted instructions. By
default it is a dry run with the stand-in and costs nothing. A real run needs the key, `--spend` and `--budget-usd`; it
refuses to start when the most it could cost is over the budget.

## Not production-ready
- The `core` profile (database, cache, migration, API, worker, web) starts in production mode in `scripts/container_smoke.sh`; the engines, sign-in server, video and media services have only run on the harness and the private test server, not from this file as it is. Compose files, env names for Zulip's `SETTING_*`/`SECRETS_*`, Jitsi env and MinIO tag need a first-boot pass.
- Image digests for Docker Hub and ghcr images are pinned in `docker-compose.yml`; Keycloak and MinIO (quay.io) are still tag-only (docs/security/SUPPLY_CHAIN.md). Tags marked `[UNVERIFIED]` were not checked for currency; MinIO's community distribution status needs a decision.
- No HA, no CDN, no OpenSearch for Mastodon. Monitoring and log shipping have designs and config: the files pass `promtool check rules/config`, `amtool check-config`, `vector validate` and Loki's `-verify-config` (2026-12-19), but the stack itself has **not run**; the backup scripts were run end to end only against a throw-away database on the build machine (selftest above), never on a real server: alert rules and redacting Vector configs in `infra/monitoring/` (docs/security/MONITORING.md; no `/metrics` endpoint exists in the app yet), encrypted append-only backups, systemd timers and a restore-drill script in `infra/backup/` (docs/security/BACKUP_AND_RESTORE.md). Until a human provisions the telemetry and backup hosts and runs the first restore drill, treat backups as not working.
- Keycloak webhook extension for `/v1/account/keycloak/events` is not selected or installed.
- Zulip mobile push for the branded app needs our own Apple/Google keys; until then it will not work.
- Secrets are env variables on one host; move to a secret manager for production.
- Jitsi: JWT auth is on and guests are off. Agora's call links (`requests` intro calls, `bots`, paper rooms, Over My Shoulder) go through `/meet/<kind>/<ref>`, which hands each member a fresh signed link; verified live 2026-12-06 with `infra/deploy/test-server/e2e.sh video` (two members, media through the videobridge on UDP 10000; unsigned, expired, wrong-room and forged tokens refused). The chat engine's call button (it used to point at the public meet.jit.si, third-pass audit N7) now links to `https://app.<DOMAIN>/meet/chat/<id>` (compose `SETTING_JITSI_SERVER_URL`, organization value pinned and checked at API start by `bridge/realm_policy.py`), which signs a link to Agora's Jitsi like every other call. Peer-to-peer media is off (`ENABLE_P2P=0`): two-person calls also go through the videobridge, so members never see each other's IP address; no third-party requests (Gravatar, jitsi.net STUN), the bridge uses no STUN (`JVB_DISABLE_STUN=1`, address from `JVB_ADVERTISE_IPS`). After a deploy check: chat compose box call button -> URL starts with `https://app.<DOMAIN>/meet/chat/`; `curl -s https://meet.<DOMAIN>/config.js | grep -A2 'config.p2p'` shows `enabled: false`. No TURN server is deployed: members on networks that block UDP 10000 cannot get media.
- Legal: privacy jurisdiction/region, terms, age gating (see CLAUDE.md, privacy defaults), and data-protection review are human tasks.

## Test server: secure analysis sandbox (Neutral Ground, Traveling Analysis, Score, Referee, Look Then Pay)
Overlay `infra/deploy/test-server/compose.sandbox.yml`: `exec-docker` (its own Docker daemon, Docker-in-Docker, on the
internal network `sandbox` only, no bridge network, no route out), `ng-executor` (the only Docker client: TLS client
cert, Ed25519 public key only, no database credentials) and `exec-worker` (runs only the `@exec` jobs; the general
worker gets `AGORA_WORKER_EXCLUDE=@exec`). api/worker/exec-worker send signed envelopes to `ng-executor` over the
internal network `exec`. The host Docker socket is mounted nowhere.
- Settings and keys: `sudo deploy/test-server/sandbox-setup.sh env` (setup.sh calls it), then recreate
  `api worker exec-worker ng-executor`. Job image (digest-pinned, loaded from the host because exec-docker cannot
  pull): `sudo deploy/test-server/sandbox-setup.sh image` after `./dc --profile all up -d exec-docker`.
- Live proof: `/opt/agora/infra/deploy/test-server/sandbox-check.sh` (wiring checks, then two fresh members open a
  Neutral Ground, run a job in a sandbox container that reports it had only `lo`, sign, read, wipe).
- Changing the job image: update IMAGE/DIGEST in sandbox-setup.sh, rerun `env` and `image`, recreate the four services.

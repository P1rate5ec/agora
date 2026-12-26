# Agora on one small server (2 CPU, 8 GB)

Everything the phone app and the web app need, on one Linux host with Docker: Agora's API, worker and web app, the
sign-in service, the chat engine, the feed engine, media storage and their databases. One script installs it.

Launch core only. Left out on purpose: video calls (need UDP 10000 and about 1.5 GB more), the self-hosted embedding
model (matching uses word overlap), payments, workspaces and the code sandbox. Their screens stay hidden.

## Everything to type, on one page

For a rented server with Ubuntu 24.04, 2 CPUs, 8 GB memory and at least 60 GB of disk, behind a Cloudflare tunnel, on a zone
`example.com` with other sites on it. Sign in to the server (`ssh <user>@<server>`) and type the lines one by one. Every script
says in plain words what it does and ends with an error when something is wrong; running one again is safe.

**The first day** (about two hours, most of it waiting)

```sh
# 1. Docker, a few tools, and 4 GB of swap
sudo apt update && sudo apt install -y docker.io docker-compose-v2 docker-buildx git unzip age restic tmux
sudo fallocate -l 4G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
# 2. Agora's code
sudo git clone <address of the repository> /opt/agora
cd /opt/agora
# 3. The tunnel: in the Cloudflare dashboard, Networks > Tunnels > Create. Copy the install command shown there and run it
#    here. Then add six public hostnames, all to http://127.0.0.1:8480 :
#    agora-app, agora-api, agora-id, agora-chat, agora-social, agora-media   (.example.com)
# 4. Install (tmux: a lost connection does not end it; "tmux attach" brings it back)
tmux
sudo AGORA_INGRESS=tunnel AGORA_HOST_PREFIX=agora- infra/deploy/small-server/install.sh example.com
# 5. Real e-mail, backups and alarms: fill in the lines named under Settings, Backups and "Being told", then the same again
sudo nano infra/.env
sudo infra/deploy/small-server/install.sh example.com
sudo infra/deploy/small-server/watchdog.py test        # a message must reach you now
sudo cat /etc/agora/recovery-sheet.env                 # into your password manager
```

**Afterwards** (always `cd /opt/agora` first)

| When | Type |
|---|---|
| Is all well? | `sudo infra/deploy/small-server/health.sh` |
| A new version | `tmux`, then `sudo infra/deploy/small-server/update.sh` (goes back by itself when it fails) |
| The new version is bad after all | `sudo infra/deploy/small-server/update.sh --rollback` (what was written since is lost) |
| A feature on, for testers | `sudo infra/deploy/small-server/feature.sh on surveys` |
| ... for everybody, or off | `sudo infra/deploy/small-server/feature.sh on surveys ga`, `... feature.sh off surveys` |
| A backup now, or which exist | `sudo infra/deploy/small-server/backup.sh run`, `... backup.sh list` |
| An alarm came, or a line says FAIL | "If something breaks", below |
| The server is gone | "Restore", below: a new server, the recovery sheet, the recovery key |
| A setting in `infra/.env` changed | `sudo infra/deploy/small-server/install.sh example.com` |

One tool per job: `health.sh` looks and prints, `watchdog.py` tells you (every 2 minutes, by itself), `update.sh`,
`feature.sh` change something and judge the result with `health.sh`. While one of these two works, the watchdog stays quiet
(`install.sh` on a running server can cause one alarm and one "recovered").

## Install

Needs Docker Engine with Compose v2, `openssl`, `python3`, `curl`; 8 GB memory; about 25 GB free disk; linux/amd64.

```sh
# from the unpacked server zip (or a clone of the repository)
AGORA_INGRESS=tunnel infra/deploy/small-server/install.sh <domain>     # behind a Cloudflare tunnel
AGORA_INGRESS=direct infra/deploy/small-server/install.sh <domain>     # public ports 80/443, free certificates
AGORA_HOST_PREFIX=agora- AGORA_INGRESS=tunnel infra/deploy/small-server/install.sh example.com   # agora-app.example.com, ...
```

`install.sh` is safe to run again (after changing a setting, or to repair; new versions go in with `update.sh`, below). It makes `infra/.env` with random secrets, loads
`agora-images.tar.gz` if it sits next to it (otherwise builds the two Agora images, 20-30 minutes on 2 CPUs), pulls
the rest, prepares the databases, starts everything, wires the engines to Agora, sets up sign-up and test logins, and
ends with `health.sh`. About 15 minutes with the prebuilt images. Afterwards use `infra/deploy/small-server/dc`
(docker compose with the right files and profiles), for example `dc ps`, `dc logs -f api`.

Give the server 4 GB of swap first (once). Building an update here needs up to 2 GB on top of the running services:

```sh
sudo fallocate -l 4G /swapfile && sudo chmod 600 /swapfile
sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
echo 'vm.swappiness=10' | sudo tee /etc/sysctl.d/90-agora.conf && sudo sysctl -q --system
```

`install.sh` ends with an error when Agora is not healthy; running it again is safe.

Options (environment variables for `install.sh`, kept in `infra/.env`):
- `AGORA_INGRESS` `direct` (default) or `tunnel`. `AGORA_TUNNEL_PORT` (default 8480).
- `AGORA_SIGNUP` `open` (default: anyone can sign up with e-mail and password) or `invite` (only logins made with
  `accounts.sh`). Opening the real service to the public is the owner's decision, after a pen test and a lawyer's advice.
- `AGORA_HOST_PREFIX` (default empty): see Addresses.
- `AGORA_TEST_LOGINS`: usernames for the test logins (default `owner tester1 tester2`).
- `AGORA_OPS_ALLOW_IP`: the one address allowed to open the sign-in admin pages (default: none from outside). Direct
  mode only: through a tunnel they stay closed to everybody; use `ssh -L` to the server instead.
- `AGORA_TUNNEL_CONTAINER_IP`: only if cloudflared runs as a container on the `agora_edge` network instead of on the
  host: its fixed address there.

## Addresses

With domain `D` the services answer at `app.D` (web app), `api.D`, `id.D` (sign-in), `chat.D`, `social.D`, `media.D`.
`D` itself redirects to `app.D`. With `AGORA_HOST_PREFIX=agora-` they are `agora-app.D`, `agora-api.D`, `agora-id.D`,
`agora-chat.D`, `agora-social.D`, `agora-media.D` instead, and the bare `D` is not served (use this when `D` is a zone
with other sites on it). Below, `P` stands for the prefix (empty or `agora-`). A landing page is separate.

The iPhone build calls exactly: `https://Papi.D`, `https://Pid.D/realms/agora` (OpenID Connect, client `agora-mobile`,
PKCE S256, redirect `org.agora.app:/oauth2redirect`), `https://Pchat.D`, `https://Psocial.D`, `https://Pmedia.D`,
`https://Papp.D` (links). No pinned certificate. Set the same names in `mobile/ios-testflight/agora-ios.env`.

Certificates: Cloudflare's free Universal SSL covers names one level under the zone. With the prefix layout on the
zone itself every name is one level deep; with `D` a subdomain (`app.agora.example.com`) a proxied tunnel needs
Advanced Certificate Manager. In direct mode Caddy gets free Let's Encrypt certificates (DNS-only records).

DNS:
- direct: `A D` and `A *.D` -> server IP (or one `A` record per name with a prefix), DNS-only (grey cloud). Open tcp 80,
  tcp 443, udp 443.
- tunnel: a Cloudflare tunnel with public hostnames `Papp.D`, `Papi.D`, `Pid.D`, `Pchat.D`, `Psocial.D`, `Pmedia.D`
  (and `D` without a prefix), all to `http://127.0.0.1:8480`. The containers reach those names through public DNS (out through Cloudflare and back),
  so the server needs outbound HTTPS.

## Ports

| Port | Where | What |
|---|---|---|
| tcp 80, 443, udp 443 | public, direct mode only | Caddy (HTTPS, HTTP/3) |
| tcp 127.0.0.1:8480 | loopback, tunnel mode only | Caddy, plain HTTP for cloudflared |
| tcp 127.0.0.1:8025 | loopback | mail catcher web page (only while no real mail relay is set) |

Nothing else is published. Containers talk on internal Docker networks; databases sit on a network with no route out.

## Services (versions, memory)

Memory measured on 2026-12-25 on a 4-core test machine after install, idle and during a 40-second burst of phone
calls (the API's per-member rate limit answered most of them). Caps are `mem_limit` in `compose.small.yml`.

| Service | Image (pinned by digest in the compose files) | Used | Cap |
|---|---|---|---|
| api | agora/api (services/Dockerfile, Python 3.12, uid 10001) | 190-240 MiB, 67% of one core in the burst | 640m |
| worker | agora/api | 180 MiB | 448m |
| migrate (runs once) | agora/api | - | 512m |
| web | agora/web (web/Dockerfile, Node 22, user node) | 80 MiB | 320m |
| agora-db | pgvector/pgvector:pg16 | 45-100 MiB | 512m |
| agora-redis | redis:7-alpine | 4 MiB | 64m |
| keycloak (sign-in) | quay.io/keycloak/keycloak:26.8.4 | 550-630 MiB | 768m |
| zulip (chat engine) | ghcr.io/zulip/zulip-server:12.7-0 | 1.40-1.42 GiB | 2g |
| zulip-db | zulip/zulip-postgresql:14 | 45-60 MiB | 384m |
| zulip-rabbitmq | rabbitmq:4.2 | 115 MiB | 256m |
| zulip-redis, zulip-memcached | redis:alpine, memcached:alpine | 6, 12 MiB | 64m, 96m |
| mastodon-web (feed engine) | ghcr.io/mastodon/mastodon:v4.7.7 | 360-410 MiB | 768m |
| mastodon-sidekiq | same | 320-330 MiB | 512m |
| mastodon-streaming | ghcr.io/mastodon/mastodon-streaming:v4.7.7 | 62 MiB | 128m |
| mastodon-db, mastodon-redis | postgres:16-alpine, redis:7-alpine | 33, 5 MiB | 384m, 96m |
| minio (media) | bitnamilegacy/minio:2025.7.23 | 78 MiB | 448m |
| engine-edge (sign-in rate limits) | nginx:1-alpine | 6 MiB | 64m |
| caddy | caddy:2 (2.11) | 15-22 MiB | 128m |
| mailpit (mail catcher) | axllent/mailpit:v1.34.1 | 10 MiB | 64m |

Total in use: about 3.7 GiB. CPU at rest: under 5% of one core in total. The caps add up to more than the real use
on purpose; the host keeps about 4 GB free for page cache and bursts.

User 10001 and read-only root filesystem: the Agora images (api, worker, migrate) run as uid 10001 and write only to
`/app/.cache` and `/tmp`; the web app runs as `node`. The upstream engines cannot meet that rule: the chat engine
runs supervisord, nginx and PostgreSQL clients as root and writes all over its filesystem; the feed engine, the
sign-in service, RabbitMQ, MinIO and the databases write outside `/data` and `/tmp` too. They run as their upstream
images ship them, with `no-new-privileges` where the base compose file sets it.

## Whose address the services see

Rate limits and sign-in budgets count per visitor address, so every service must see the visitor, not the proxy.

- **direct**: Caddy sees the visitor's connection itself and replaces any forwarding header the visitor sends.
- **tunnel**: every request reaches Caddy from cloudflared, so the visitor's address comes from Cloudflare's
  `CF-Connecting-IP` header, which Cloudflare writes itself. Caddy believes it only on connections from the tunnel's own
  end: one address (`AGORA_TUNNEL_PEER`, looked up by `install.sh`). Other containers cannot use it, and the port is on
  the server's loopback only. If the address cannot be found, nobody is believed and all visitors count as one.
- Behind Caddy, the API, the sign-in edge, the chat engine and the feed engine believe `X-Forwarded-For` from Agora's own
  proxies only. `infra/caddy/test/visitor-test.sh` checks both modes, with visitors who send false headers.
- In the Cloudflare dashboard leave "Remove visitor IP headers" and "Pseudo IPv4: Overwrite headers" off.

## Switching a feature on or off

Everything beyond the launch core is installed but off. `feature.sh` switches one at a time, in about a minute:

```sh
sudo infra/deploy/small-server/feature.sh list               # every feature and what it still needs
sudo infra/deploy/small-server/feature.sh status surveys       # the full check for one
sudo infra/deploy/small-server/feature.sh on surveys           # staff and invited testers; "on surveys ga" = everybody
sudo infra/deploy/small-server/feature.sh off surveys          # takes it back; nothing is deleted
```

It refuses when something is missing and says what. Two examples: `vault` needs `seal` first, and `seal` needs a random key:
`feature.sh keys seal`, `feature.sh on seal`, `feature.sh on vault`. It also puts the settings back by itself when Agora is not healthy afterwards. The
settings from before the last switch are kept in `/var/lib/agora-rollback/feature`. The weekly routine: `docs/RELEASE.md`.
Video calls are not on this server, so features that are a call (Over My Shoulder) stay blocked here.

## Backups

Every night (02:10) `backup.sh` stores, encrypted: the four databases (Agora, sign-in, chat, feed), uploaded photos and
files, the chat engine's own data, certificates, and the settings with all their secrets. They are locked with a **recovery key
whose private half is never on the server**: whoever steals the server or the bucket cannot read them, and neither can
you without that key.

| Volume | Holds | After a month (estimate, tens of testers) | In the backup |
|---|---|---|---|
| agora-db | Agora's and the sign-in service's databases | under 200 MB | yes, dumped |
| zulip-db, zulip-data | chats, the chat engine's secrets, uploads in chat | under 1 GB | yes |
| mastodon-db | feed posts, follows | under 500 MB | yes, dumped |
| minio-data | feed photos and media | 1-5 GB, depends on photos | yes |
| caddy-data | certificates (direct mode) | MB | yes, without the access logs |
| agora-keys | keys of single short-lived records (a feature that is off at launch) | KB | no, on purpose: a deleted key must stay deleted (`docs/security/KEYS_AND_ERASURE.md`) |
| agora-redis, zulip-redis, zulip-rabbitmq, mastodon-redis | caches and queues | small | no, they fill up again |
| files `infra/.env`, `infra/env/*.env`, `accounts.txt` | every secret and setting | KB | yes |

Kept: every night for 15 days, then one a week for 8 weeks and one a month for 3 months. So an account that was
deleted is gone from the last backup after about three months; the privacy policy has to say so.

### Turn them on (once, about 15 minutes)

1. **Make the recovery key on your own computer, not on the server.** Mac: `brew install age`. Linux: `apt install age`.
   ```sh
   age-keygen -o agora-recovery.key
   ```
   It prints `Public key: age1...`. Keep the file `agora-recovery.key` on two USB sticks in two places (or a printout: it is one
   short line). **If it is lost, the backups can never be opened.** Nobody can make a new one for old backups.
2. **Make a bucket.** Cloudflare: Storage & databases > R2 > Create bucket (private; for example `agora-backups`). Then
   API Tokens > Manage > Create: permission **Object Read & Write**, **only this bucket**. Note the access key id, the
   secret access key and the endpoint `https://<account id>.r2.cloudflarestorage.com`. Any other S3-compatible store works too.
3. **On the server**, add to `infra/.env` (the public key, never the private one):
   ```
   BACKUP_AGE_RECIPIENTS=age1...
   BACKUP_S3_ENDPOINT=https://<account id>.r2.cloudflarestorage.com
   BACKUP_S3_BUCKET=agora-backups
   BACKUP_S3_ACCESS_KEY_ID=...
   BACKUP_S3_SECRET_ACCESS_KEY=...
   ```
   and run `sudo infra/deploy/small-server/backup.sh setup` (or `install.sh` again). It runs the first backup at once.
4. **Save the recovery sheet**: `sudo cat /etc/agora/recovery-sheet.env`, paste it into your password manager. A restore needs
   two things: this sheet and the recovery key. Keep them apart.
5. **Lock the bucket** (recommended). The server can delete from its own bucket, so somebody who takes over the server could too. In the
   bucket's settings add three lock rules of **14 days**, for the prefixes `agora/data/`, `agora/snapshots/` and `agora/keys/`. Not for the whole
   bucket (the backup program has to remove its own lock files) and not longer (nightly copies are removed after 15 days).

Without the four `BACKUP_S3_*` lines the backups go to `/var/backups/agora-restic` on the server's own disk (3 days and
two weeks' worth) and every report warns that they are lost together with the server.

### Is it working?

- `health.sh` prints how old the newest backup is and **fails** when it is older than 26 hours or the last run failed.
- `sudo infra/deploy/small-server/backup.sh list` shows what exists; `backup.sh run` makes one now.
- Why it failed: `sudo journalctl -u agora-small-backup -n 40`.
- Optional: `BACKUP_PING_URL=<address>` is opened after every good backup. A free "dead man's switch" service then
  e-mails you when a night is missed, also when the whole server is down.
- Every Sunday the store itself is checked (a sample of the data is read back).

It runs at the lowest CPU and disk priority and may use 768 MB of memory at most.

## Restore

For a lost or broken server. Allow about an hour. What was written after the last backup is lost.

1. Rent a **fresh** server like the old one (Ubuntu 24.04, 2 CPU, 8 GB), install Docker Engine with the compose plugin.
2. Put the Agora code on it: `git clone` the repository, or unpack the server zip. Use the version that was running, or a
   newer one; not an older one.
3. Copy your recovery sheet onto it, for example as `/root/sheet.env` (`sudo nano /root/sheet.env`, paste, save).
4. ```sh
   sudo infra/deploy/small-server/restore.sh /root/sheet.env
   ```
   It asks for the recovery key: open `agora-recovery.key` on your computer and paste the line that starts with
   `AGE-SECRET-KEY-1`. It is kept in memory only. Then it brings back settings, files and databases, starts Agora and ends with
   the health check. `--list` shows all backups, `--run <name>` takes an older one.
5. Point Agora's names at the new server: direct mode, change the DNS `A` records; tunnel mode, install cloudflared here with
   the same tunnel, and stop it on the old server.
6. Sign in, open a chat, look at a photo. Accounts that were deleted after the backup was made are back: delete them again.
7. `sudo infra/deploy/small-server/backup.sh setup` (backups on again), then `sudo rm /root/sheet.env`.
8. If the old server may have been broken into, every secret on it is known: change them (`docs/security/CREDENTIALS.md`).

On a server that already has Agora data `restore.sh` stops, unless you add `--replace` and confirm.

### Practice (do this once before real members join, then every three months)

Nobody knows whether a backup works until it has been restored. On a spare server, rented for an hour, do steps 1 to 3 and then:

```sh
sudo infra/deploy/small-server/restore.sh /root/sheet.env --drill
```

It restores everything into a copy that has no way out (no mail, no push, no contact with the real server), starts the
services, and prints `DRILL PASSED` with the number of members, messages, posts and files that came back. Compare these
with the real server, write down the date and how long it took, then **delete the rented server**: it holds real
members' data. A quicker check of the two main databases only, on any computer with Docker, `restic` and `age`:
`BACKUP_ENV=sheet.env AGE_IDENTITY_FILE=agora-recovery.key infra/backup/restore-drill.sh`.

## Update

```sh
sudo infra/deploy/small-server/update.sh                       # from a git clone: the newest version of its branch
sudo infra/deploy/small-server/update.sh --from new-server.zip # from a new server package
```

Run it in `tmux` or `screen`, so that a lost connection does not end it. In order: checks (healthy now? enough disk?), a
backup, new code and images while Agora keeps running, stop, a copy of the data on this server, start with the database
migrations, health check. **If anything fails it puts the old version, settings and data back by itself** and says so.
Members cannot reach Agora for about 3 to 10 minutes near the end, and for 20 to 30 when the new version does not start and
it has to go back; pick a quiet hour.
**If the server restarts or the update is killed half way**, it also goes back by itself: within a minute or two of the
restart, or five minutes after the end of what was still running (systemd timer `agora-update-recover`, on only during an
update). `sudo infra/deploy/small-server/update.sh --rollback` does the same at once. Each update also removes images that
no version needs any more, so weekly updates do not fill the disk.

Tests of this folder: `test/rollback-test.sh`, `test/mail-test.sh` (no Docker), `test/config-test.sh` (Compose only) and
`test/server-drill.sh` (Docker, about two hours: a whole pretend server with systemd that is installed, updated, broken,
cut off, filled up, restarted, wiped and restored; `server-drill.sh real-engines` with the real chat and feed engines).

If a problem shows up later, `update.sh --rollback` goes back within a week; everything written since the update is then
lost, so for a small problem wait for a fixed version instead. The copy (`/var/lib/agora-rollback`, readable by root
only) is not encrypted, like the live databases. It stays until another update has passed its checks and its backup,
and is removed after a week by a daily job (`agora-rollback-expire`), with or without backups. An update that stopped
half way is inside that week too: run `--rollback` soon.

## Settings

Names only; `install.sh` and `infra/scripts/gen-secrets.sh` write them. Every `*_PASSWORD`, `*_SECRET*`, `*_KEY*` and
`*_TOKEN` in `infra/.env` is **random** (made on the server, never sent anywhere), except:
- **Owner enters** (for real e-mail): `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`. With Resend:
  host `smtp.resend.com`, port 465, user `resend`, password = a Resend API key, from = an address on a domain verified
  in Resend (it asks for DNS records). Then run `install.sh` again: it turns e-mail confirmation on.
- **Owner enters, optional**: `ANTHROPIC_API_KEY` (real AI replies; without it AI features use a stand-in).
- **Owner enters, for backups**: `BACKUP_AGE_RECIPIENTS`, `BACKUP_S3_ENDPOINT`, `BACKUP_S3_BUCKET`, `BACKUP_S3_ACCESS_KEY_ID`,
  `BACKUP_S3_SECRET_ACCESS_KEY`; optional `BACKUP_S3_PREFIX`, `BACKUP_S3_REGION`, `BACKUP_PING_URL` (Backups, above).
- **Owner enters, to be told when something breaks**: `WATCH_EMAIL`, `WATCH_WEBHOOK_URL`, `WATCH_PING_URL` (Being told, below).
- Plain settings: `AGORA_TEST_LOGINS` (space-separated usernames), `DOMAIN`, `PUBLIC_SCHEME`, `AGORA_INGRESS`, `AGORA_SIGNUP`, `AGORA_MIN_AGE=18`, `AGORA_OPS_ALLOW_IP`.

`install.sh` sets `SMTP_AUTH` from whether `SMTP_USER` is filled in. Turning confirmation on applies to existing
members too: those with an unconfirmed address are asked at their next sign-in. The test logins count as confirmed.

Until real mail is set up, mail stays on the server (mail catcher) and e-mail confirmation is off, so people can still
sign up with e-mail and password. Password-reset mails land in the catcher, readable at `http://127.0.0.1:8025` on
the server (for example through `ssh -L 8025:127.0.0.1:8025`).

## Health, logs, migrations

- `infra/deploy/small-server/health.sh` checks every public name end to end, the background jobs, the tunnel (or the
  certificates), the disk, the age of the newest backup and unfinished updates, and prints memory per container. `--services`:
  only what the running version is judged by. Exit code 0 = healthy. It only prints; the watchdog (below) sends the messages.
- Logs: at most 5 files of 10 MB per container (`dc logs`), Caddy's access log 14 days without visitors' addresses.
- Web path for an uptime check: `https://Papi.D/healthz` (answers `{"status":"ok"}`). Container health checks are in
  the compose files (`dc ps` shows them).
- Database migrations: `infra/deploy/small-server/dc run --rm migrate` (Alembic `upgrade head`; `install.sh` runs it).
  Going back: `update.sh --rollback`.

## Being told when something breaks (watchdog)

A small program on the server (`watchdog.py`, no extra containers) looks every 2 minutes at: API, website, sign-in,
chat, feed, the certificate (and the tunnel, in tunnel mode), every container, the database and its connections, the
background worker's heartbeat, failing jobs, stuck deliveries, disk, memory, swap and the age of the newest backup.

It sends **one message when something changes**, not one per look: a check must fail twice in a row (about 4 minutes),
and "recovered" follows after two good looks. A problem that lasts is repeated once a day, never more than 6 messages
an hour. While `update.sh` or `feature.sh` runs it waits. A message that could not be sent is tried again. Messages hold names of checks and numbers, nothing about
members.

Turn it on (5 minutes), in `infra/.env` (`sudo nano infra/.env`), one or both:
```
WATCH_EMAIL=you@example.org
WATCH_WEBHOOK_URL=https://ntfy.sh/<a long random topic name>
```
(e-mail needs a real mail relay, `SMTP_*`: the on-server mail catcher does not count; the webhook can be any address that
takes a plain-text POST)
then `sudo infra/deploy/small-server/watchdog.py setup` and `sudo infra/deploy/small-server/watchdog.py test`.
`watchdog.py status` looks once and prints, sending nothing. History: `journalctl -u agora-watchdog`.

E-mail leaves through the same relay as Agora's own mail: if the relay is the thing that broke, only the webhook
reaches you. Set both.

### The outside check (the server cannot report its own death)

Pick at least one; none needs GitHub. Agora signs you up for nothing.

1. **Another computer you have** (a home machine, a second small server): copy `watchdog.py` and `watchdog_checks.py`
   there and run every 5 minutes (cron, or launchd on a Mac):
   ```sh
   WATCH_WEBHOOK_URL=https://ntfy.sh/<topic> python3 watchdog.py outside https://Papi.D/healthz https://Papp.D/signin
   ```
   For e-mail there, pass `--env-file` with `WATCH_EMAIL` and `SMTP_*`, and keep `services/agora/smtp.py` at the same
   relative path (a copy of the repository does).
2. **A "dead man's switch"** (for example healthchecks.io, free tier, or a self-hosted one): put its address in
   `WATCH_PING_URL`, tell the service to expect a visit every 5 minutes, and run `watchdog.py setup`. The watchdog opens
   it after every run, but not while there is a problem it could not tell you about. So this one setting is enough to
   hear of everything, a dead server included; with `WATCH_EMAIL` or `WATCH_WEBHOOK_URL` as well you also hear what it is.
3. **A free uptime monitor** of your choice, pointed at `https://Papi.D/healthz` (answers `{"status":"ok"}`).

Staff also see a "Health" tab under Operations in the web app: status in plain words, slowest API routes, error rate,
queues, and each new feature's first week.

## If something breaks

Start with `sudo infra/deploy/small-server/health.sh`; the lines with FAIL say what.

| What you see | Why | Do |
|---|---|---|
| `FAIL  tunnel`, all else ok | cloudflared is down, or its token was revoked or replaced | `systemctl status cloudflared`; in the Cloudflare dashboard, Networks > Tunnels: is it healthy? A new token: `sudo cloudflared service uninstall`, then the install command shown there. Agora itself needs no restart |
| `FAIL  certificate` | direct mode: port 80 or 443 closed, or the DNS record gone, so renewal fails | open them again; `dc restart caddy`; `dc logs --tail 50 caddy` |
| `FAIL  disk` | photos, or backups on this disk | `docker system df`, `sudo du -xh --max-depth=2 /var | sort -h | tail`. Safe to remove: `docker builder prune -f`, `docker image prune -f`. Never `docker volume prune` or `docker system prune --volumes`: that deletes Agora's data. Backups on this disk: move them off (Backups). At 100% the databases stop until there is room, then come back by themselves; nothing already saved is lost |
| `FAIL  container ...` | it crashed, or ran out of its memory cap | `dc logs --tail 50 <service>`, then `dc up -d <service>` |
| `FAIL  background jobs` | the worker hangs or cannot start | `dc logs --tail 50 worker`, then `dc restart worker` |
| `FAIL  an update stopped half way` | the server restarted or the update was killed | wait 10 minutes: it goes back by itself. Still there: `sudo .../update.sh --rollback` |
| alarm `memory` or `swap` | something uses more than usual | `docker stats --no-stream`; `dc restart <the largest>` |
| alarm `scheduled jobs` or `stuck deliveries` | one background job fails; members may miss a message | `dc logs --tail 200 worker`; send the lines with "error" to whoever writes the code |
| `FAIL  backups` | the store refused or was not reached | `sudo journalctl -u agora-small-backup -n 40`; after fixing it `sudo .../backup.sh run` |
| the server restarted | everything comes back by itself in 3 to 6 minutes; a missed nightly backup is made then | `health.sh` after ten minutes |

`dc` is `infra/deploy/small-server/dc`.

## Outside services called

Let's Encrypt (direct mode only), the mail relay once set, Anthropic only if `ANTHROPIC_API_KEY` is set, Docker image
registries at install, the backup bucket once set. OpenAlex (paper import) only if a member uses it. No analytics, no other third parties.

## Test logins

`accounts.sh` (run by `install.sh`) makes the logins named in `AGORA_TEST_LOGINS` (default `owner tester1 tester2`) with random passwords written only to
`infra/deploy/small-server/accounts.txt` on the server (mode 600). Those three sign in with a password only. Everyone
who signs up gets the sign-in service's default: an authenticator app at first sign-in. `accounts.sh name1 name2`
adds more. Never paste these passwords into a chat.

## What was tested (2026-12-25, on a 4-core Linux test machine, not on the target server)

`install.sh agora.test`, and again `AGORA_HOST_PREFIX=agora- install.sh kubotest.test`, in tunnel mode behind a stand-in for Cloudflare (Caddy with its own certificate on the host),
then `health.sh`: all six checks ok. Through it, with a phone-sized browser using the iPhone app's exact sign-in
settings: sign-up with e-mail and password, authenticator setup, code returned to `org.agora.app:/oauth2redirect`,
token exchange; password sign-in; age check (18+, a 17-year-old refused with a neutral message); connect request and
accept; chat sign-in for both members (`POST /v1/chat/session` 200) and the intro chat created; feed and questions;
one member cannot read another's notifications; password-reset mail arrives; account lockout after wrong passwords;
in-app account deletion removes the account everywhere, sign-in identity included; the web app signs in and opens
onboarding. Not tried: a real iPhone or an Xcode archive, direct mode with real certificates, real e-mail delivery.

Backups, restore and update, on the same kind of machine with the real databases and engines, a small amount of test data, a stand-in S3 store
and a stand-in web app: the nightly job to the store; `health.sh` failing on a store that cannot be reached and on a 30-hour-old backup; local-only mode
with its warnings; the server and its disks deleted, then `restore.sh` on a new one (about 4 minutes): checksums of members, sign-in accounts, chat messages,
posts and stored files were the same as before; a wrong recovery key and a server that already has data are refused; `--drill` (about 1 minute) passed with every
network closed; `update.sh` with a new migration, `update.sh --rollback`, and a broken version whose migration deleted members: it went back by
itself with all data. Each service saw the visitor's own address in tunnel mode. Not tried: Cloudflare R2 itself and its lock rules, a real Cloudflare
tunnel, times on a real 2-CPU server with a month of data.

Proof request for the phone journey (needs a member's access token from the `agora-mobile` client):

```sh
curl -s -X POST https://Papi.D/v1/chat/session -H "Authorization: Bearer $TOKEN"   # 200 with the chat login
```

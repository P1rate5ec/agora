# Agora on one small server (2 CPU, 8 GB)

Everything the phone app and the web app need, on one Linux host with Docker: Agora's API, worker and web app, the
sign-in service, the chat engine, the feed engine, media storage and their databases. One script installs it.

Launch core only. Left out on purpose: video calls (need UDP 10000 and about 1.5 GB more), the self-hosted embedding
model (matching uses word overlap), payments, workspaces and the code sandbox. Their screens stay hidden.

## Install

Needs Docker Engine with Compose v2, `openssl`, `python3`, `curl`; 8 GB memory; about 25 GB free disk; linux/amd64.

```sh
# from the unpacked server zip (or a clone of the repository)
AGORA_INGRESS=tunnel infra/deploy/small-server/install.sh <domain>     # behind a Cloudflare tunnel
AGORA_INGRESS=direct infra/deploy/small-server/install.sh <domain>     # public ports 80/443, free certificates
AGORA_HOST_PREFIX=agora- AGORA_INGRESS=tunnel infra/deploy/small-server/install.sh example.com   # agora-app.example.com, ...
```

`install.sh` is safe to run again (upgrades, repairs). It makes `infra/.env` with random secrets, loads
`agora-images.tar.gz` if it sits next to it (otherwise builds the two Agora images, 20-30 minutes on 2 CPUs), pulls
the rest, prepares the databases, starts everything, wires the engines to Agora, sets up sign-up and test logins, and
ends with `health.sh`. About 15 minutes with the prebuilt images. Afterwards use `infra/deploy/small-server/dc`
(docker compose with the right files and profiles), for example `dc ps`, `dc logs -f api`.

Options (environment variables for `install.sh`, kept in `infra/.env`):
- `AGORA_INGRESS` `direct` (default) or `tunnel`. `AGORA_TUNNEL_PORT` (default 8480).
- `AGORA_SIGNUP` `open` (default: anyone can sign up with e-mail and password) or `invite` (only logins made with
  `accounts.sh`). Opening the real service to the public is the owner's decision, after his pen test and lawyer.
- `AGORA_HOST_PREFIX` (default empty): see Addresses.
- `AGORA_TEST_LOGINS`: usernames for the test logins (default `owner tester1 tester2`).
- `AGORA_OPS_ALLOW_IP`: the one address allowed to open the sign-in admin pages (default: none from outside).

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
| keycloak (sign-in) | quay.io/keycloak/keycloak:26.8.2 | 550-630 MiB | 768m |
| zulip (chat engine) | ghcr.io/zulip/zulip-server:12.6-0 | 1.40-1.42 GiB | 2g |
| zulip-db | zulip/zulip-postgresql:14 | 45-60 MiB | 384m |
| zulip-rabbitmq | rabbitmq:4.2 | 115 MiB | 256m |
| zulip-redis, zulip-memcached | redis:alpine, memcached:alpine | 6, 12 MiB | 64m, 96m |
| mastodon-web (feed engine) | ghcr.io/mastodon/mastodon:v4.7.3 | 360-410 MiB | 768m |
| mastodon-sidekiq | same | 320-330 MiB | 512m |
| mastodon-streaming | ghcr.io/mastodon/mastodon-streaming:v4.7.3 | 62 MiB | 128m |
| mastodon-db, mastodon-redis | postgres:16-alpine, redis:7-alpine | 33, 5 MiB | 384m, 96m |
| minio (media) | bitnamilegacy/minio:2025.7.23 | 78 MiB | 256m |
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

## Data and backups

| Volume | Holds | After a month (estimate, tens of testers) | Back up |
|---|---|---|---|
| agora-db | Agora's database (members, profiles, requests, questions) | under 200 MB | yes, `pg_dump` nightly |
| zulip-db, zulip-data | chats, uploads in chat | under 1 GB | yes |
| mastodon-db | feed posts, follows | under 500 MB | yes |
| minio-data | feed photos and media | 1-5 GB, depends on photos | yes |
| agora-keys | the API's encryption keys (local key service) | KB | yes, with the database, or data is unreadable |
| caddy-data | certificates (direct mode) | MB | optional |
| agora-redis, zulip-redis, zulip-rabbitmq, mastodon-redis | caches and queues | small | no |
| files: `infra/.env`, `infra/env/*.env` | every secret and setting | KB | yes, encrypted |

## Settings

Names only; `install.sh` and `infra/scripts/gen-secrets.sh` write them. Every `*_PASSWORD`, `*_SECRET*`, `*_KEY*` and
`*_TOKEN` in `infra/.env` is **random** (made on the server, never sent anywhere), except:
- **Owner enters** (for real e-mail): `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`. With Resend:
  host `smtp.resend.com`, port 465, user `resend`, password = a Resend API key, from = an address on a domain verified
  in Resend (it asks for DNS records). Then run `install.sh` again: it turns e-mail confirmation on.
- **Owner enters, optional**: `ANTHROPIC_API_KEY` (real AI replies; without it AI features use a stand-in).
- Plain settings: `AGORA_TEST_LOGINS` (space-separated usernames), `DOMAIN`, `PUBLIC_SCHEME`, `AGORA_INGRESS`, `AGORA_SIGNUP`, `AGORA_MIN_AGE=18`, `AGORA_OPS_ALLOW_IP`.

Until real mail is set up, mail stays on the server (mail catcher) and e-mail confirmation is off, so people can still
sign up with e-mail and password. Password-reset mails land in the catcher, readable at `http://127.0.0.1:8025` on
the server (for example through `ssh -L 8025:127.0.0.1:8025`).

## Health, logs, migrations

- `infra/deploy/small-server/health.sh` checks every public name end to end and prints memory per container.
- Web path for an uptime check: `https://Papi.D/healthz` (answers `{"status":"ok"}`). Container health checks are in
  the compose files (`dc ps` shows them).
- Database migrations: `infra/deploy/small-server/dc run --rm migrate` (Alembic `upgrade head`; `install.sh` runs it).
  Rollback: restore the `pg_dump` taken before the upgrade, or one step back with
  `dc run --rm migrate alembic downgrade -1` and the previous images.

## Outside services called

Let's Encrypt (direct mode only), the mail relay once set, Anthropic only if `ANTHROPIC_API_KEY` is set, Docker image
registries at install. OpenAlex (paper import) only if a member uses it. No analytics, no other third parties.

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

Proof request for the phone journey (needs a member's access token from the `agora-mobile` client):

```sh
curl -s -X POST https://Papi.D/v1/chat/session -H "Authorization: Bearer $TOKEN"   # 200 with the chat login
```

# infra

Self-hosted stack definition for Agora. Static config only: nothing is deployed and nothing here was started.

- `docker-compose.yml`: profiles `core id chat social video media proxy all`. See header comments.
- `.env.example` -> `.env` via `scripts/gen-secrets.sh` (random secrets; `.env` is git-ignored).
- `caddy/Caddyfile`: the bare `DOMAIN` and www. (permanent redirect to app.), app. api. id. chat. social. meet. media. subdomains of `DOMAIN`.
- `keycloak/`: realm `agora` (clients, ORCID/Google/Apple, roles). `zulip/`, `mastodon/`: settings with doc citations.
- Validate: `make compose-config` from the repo root.

Image versions verified by web search on 2026-12-05: Keycloak 26.8.2, docker-zulip 12.6-0 (security release, re-verified 2026-12-12) (with its own sidecar images
as in upstream compose.yaml), Mastodon v4.7.3, Jitsi stable-11509-2 (existence of the Docker Hub tag not checked).
The pinned Caddy digest runs Caddy 2.11.9 and loads `caddy/Caddyfile` (checked 2026-12-19, `scripts/ci_local.sh compose`).
NOT verified (marked `[UNVERIFIED]` in the compose file): pgvector `pg16`, redis 7, postgres 16, MinIO tag. Check and pin before any real use.
Docs: `docs/ARCHITECTURE.md`, `docs/RUNBOOK.md`.

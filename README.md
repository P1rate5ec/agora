# Agora

Agora (working name in older documents: Group Study) is a private knowledge-sharing app for researchers and teams using AI. People sign up with a research profile, get matched with others (including across fields), send connect requests, hold short intro interviews, and work together in groups that include labelled AI agents. It also has a social feed and a set of trust features between groups, such as sealed timestamps, an encrypted idea vault, escrow for paying collaborators, and an IP records system. Money features (escrow, payments, paid listings, payouts) need an adult account.

Chat is a stock Zulip server and the feed is a stock Mastodon server; Agora's own backend sits beside them.

## Where things stand

Agora is pre-release: it runs only on a private test server with test accounts, and outside sign-ups are closed. See [docs/STATUS.md](docs/STATUS.md).

## What is in this repository

- `services/`: Python (FastAPI) backend, one package per feature under `services/agora/modules/`.
- `web/`: Next.js web app (runs in mock mode without a backend).
- `mobile/`: Flutter app forked from the Zulip phone app (see `mobile/UPSTREAM.md`).
- `infra/`: Docker Compose definitions for Zulip, Mastodon, Keycloak, Jitsi, Postgres, Redis and the web proxy.
- `docs/`: architecture, runbook, release and testing notes, security design.

## Documents

- [docs/STATUS.md](docs/STATUS.md): public status.
- [CLAUDE.md](CLAUDE.md): conventions and rules for the agents that build the code.
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): how the pieces fit together.
- [docs/RUNBOOK.md](docs/RUNBOOK.md): bring-up plan for the server stack (untested).
- [docs/security/](docs/security/): security design (credentials, database roles, isolation, keys, monitoring, incident playbook).
- [docs/PRIVATE_DOCS.md](docs/PRIVATE_DOCS.md): which working documents are kept private, and how to report a security problem.

## Quick start

```
make test            # backend tests (no network)
make dev             # API on :8000 with dev sign-in and fakes
cd web && npm install && cp .env.example .env.local && npm run dev   # web on :3000, mock mode
make compose-config  # validate the server definitions without starting them
```

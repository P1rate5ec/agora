# Testing and CI

Every CI job is a job of `scripts/ci_local.sh`. `.github/workflows/ci.yml` (every push and pull request) and
`.github/workflows/nightly.yml` (03:17 UTC) only set up tools and call that script, so when GitHub Actions are
unavailable (billing, outage) the same jobs run on any machine with Docker, Python 3.12 and Node 22.23.5 (web/.nvmrc; package.json engines `^22.22.2 || ^24.15.0`).

```sh
scripts/ci_local.sh                      # default set (below)
scripts/ci_local.sh services-postgres    # one job
scripts/ci_local.sh lock                 # regenerate the dependency locks after editing services/pyproject.toml
scripts/ci_local.sh pg-down              # remove the throwaway Postgres container
CI_SHARD=2/4 scripts/ci_local.sh services-sqlite   # one quarter of the backend suite, as one CI shard runs it
```

First time, from a fresh clone (Mac and Linux alike):

```sh
cd services && python3.12 -m venv .venv && .venv/bin/pip install --require-hashes -r requirements-dev.lock \
  && .venv/bin/pip install --no-deps -e . && cd ..
scripts/ci_local.sh lint services-sqlite            # backend; needs nothing else
scripts/ci_local.sh web                             # web; needs Node from web/.nvmrc
```

| Job | What it proves | Where it runs |
| --- | --- | --- |
| `lock-check` | `services/requirements*.lock` match `services/pyproject.toml` (re-compiles with the existing pins preferred and diffs) | push, local |
| `lint` | `ruff check agora tests` | push, local |
| `services-sqlite` | the backend suite on in-memory SQLite, one pytest process per `tests/<folder>`, `CI_PARALLEL` at a time | push, local |
| `services-postgres` | the same suite on Postgres 16 + pgvector (row locks, `skip_locked`, pgvector, JSONB), one database per parallel shard | push, local |
| `concurrency` | `services/tests/pg`: real threads with separate sessions racing on the same rows (escrow approval, group join, connect accept, workspace tick); skipped without Postgres | push, local |
| `migrations` | `alembic upgrade head`, `alembic check` (models == migrations), `downgrade base`, `upgrade head` on an empty Postgres/pgvector database | push, local |
| `web-contract` | `scripts/web_contract.py`: the API schema the web tests check every call against (`web/src/lib/__tests__/fixtures/openapi.json`) equals the one generated from the code with every module on; names what drifted. Fix: `npm run openapi` in `web/`, always the whole file, then the web tests | push (services job), local (part of `web`) |
| `web` | `web-contract`, `npm ci`, lint, vitest, `next build` | push, local |
| `flutter` | `flutter pub get`, `flutter analyze`, `flutter test` in `mobile/` (skipped locally when no Flutter is installed) | push, local |
| `server-scripts` | the server's own scripts with stand-ins for Docker: small-server update/rollback and mail set-up (skipped on a Mac where the script needs Linux `flock`), and the workspace install catalogue and `agora-install` in fake mode. No Docker, no root | push, local |
| `pip-audit` | `scripts/pip_audit.py`: `pip-audit` over every hashed lock (installed into `~/.cache` when missing; needs the network). See "Advisories" below | push, nightly, local |
| `e2e-mock` | `web/e2e/smoke.mock.mjs`: Chromium opens the main screens of a mock-mode build (no API, no engines); fails on 5xx, page errors, error text or an empty page | push, local |
| `compose` | `docker compose config` for all profiles, realm JSON parses, every image in `infra/docker-compose.yml` and both Dockerfile base images pinned by digest, the Caddyfile validates on the pinned Caddy image (when Docker is there), the chat e-mail template override matches the pinned engine version | push, local |
| `edge` | `infra/caddy/test/`: the real Caddyfile and `engine-edge` service on the pinned images with a stub in Keycloak's place: sign-in passes, bursts get 429, forged forwarding headers change nothing, addresses are independent (IPv6 per /64), theme files are never limited, no address in any log, access logs roll and are deleted; plus the host log cleanup on a temp folder. Needs Docker, ~3 min | push, local |
| `docs` | `scripts/check_docs.py`: the launch-core list and module counts in the docs equal `services/agora/release_manifest.json` and the module folders | push (compose job), local |
| `portable` | `scripts/portable_check.sh`: the scripts people run on their own computer use nothing a stock Mac lacks (bash 3.2, BSD tools), and the replacements in `scripts/lib/portable.sh` behave | push (Linux and macOS), local |
| `docker-build` | the API image builds from the hashed locks (with the `infra` build context), with and without `EXTRAS=embeddings` | push (compose job), local on request |
| `container-smoke` | `scripts/container_smoke.sh`: builds the API and web images, starts the `core` profile in production mode on throwaway secrets and named fakes, and requires healthy containers, a finished migration, `/healthz`, `/readyz`, API docs off, staff routes closed, the sign-in page, non-root images without baked-in secrets | push, local on request |
| `e2e-live` | `web/e2e/mvp.live.mjs` through `scripts/live_local.sh` + `scripts/live_web.sh`: real Keycloak, chat and feed engines and the Agora API in throwaway containers (~10 GB of images, ~20 min) | nightly, local on request |
| - | `scripts/live_hidden.sh`: the switched-off features (payments, deals, Look Then Pay, idea market, IP registry, Clean Title, seals, ledger, Settle It, tickles, business, surveys) walked in Chromium by six members on the real API with a throwaway Postgres; stand-in payment, chat and feed services only (~10 min; `LIVE_HIDDEN_ONLY=seal,ledger` for some, `LIVE_HIDDEN_PG_URL` for your own Postgres) | local on request |

Chats inside Agora: `web/e2e/chat-embed.mock.mjs` is run by hand (its header has the two commands). It opens conversations
in a frame against a stand-in chat server that serves the real `infra/engine-brand/static/embed.js`. For the real engine run
`scripts/live_embed.sh`: the chat engine and Keycloak behind the production edge files, the API and a production build of the
web app on `https://{app,api,chat,id}.agora.test` (app, chat and sign-in must be on one https site for the session cookies to
reach the frame), then `web/e2e/chat-embed.live.mjs` on a desktop and two emulated phones. Run it after every chat engine
upgrade. In the plain harness, `LIVE_LOCAL_CHAT_EMBED=1 LIVE_LOCAL_APP_ORIGIN=<web origin>` only switches the edge.

Default set: `lock-check lint services-sqlite services-postgres concurrency migrations web flutter e2e-mock compose edge server-scripts docs portable pip-audit`.

## How CI runs it

- On SQLite each test gets a copy of one empty database and reuses the route tables built for the first app
  (`services/tests/conftest.py`): about 50 ms of setup per test instead of one to three seconds. A failure that
  depends on the order of tests is a leak between them, so fix the test that leaves something behind.
- The backend suite is too long for one runner, so it is split: `services` runs four shards, `postgres` three, `mac`
  three plus one for the scripts and the web app. `CI_SHARD=i/N` picks the folders (`scripts/test_shards.py`, weights in
  `scripts/test_weights.txt`; a new folder counts as 30 s, refresh the weights from a CI log when shards drift apart).
- A new push to a pull request cancels its older `ci` and `codeql` runs; runs on `main` finish.
- `codeql.yml` analyses Python, TypeScript/JavaScript and the workflows on pull requests, `main` and weekly; results are
  under Security > Code scanning. There is no local job for it.
- The other checks only CI runs: `npm audit --omit=dev --audit-level=high` (in `web/`), `gitleaks detect --config
  .gitleaks.toml`, `trivy config infra/`, `scripts/public_guard.sh` and the SBOM.
- `services/tests/supplychain` fails when a workflow action is not pinned to a commit, a job has no time limit, or a
  shard split would drop a folder.

## Advisories

When `pip-audit` reports a package: update it (`scripts/ci_local.sh lock` after moving the pin) if a fixed release
exists. If none does and Agora cannot reach the faulty code, add a line to `services/pip-audit-ignore.txt` with the
advisory, an expiry date at most 60 days away and the reason, plus a test that holds the reason true. On the expiry date
the audit fails again.

## Sign-in rules

`services/tests/live/test_signin_live.py` and `test_signin_detours_live.py` start one throwaway Keycloak and go through the real
sign-in pages with an authenticator app, a passkey, a security key, recovery codes, a mail inbox and an outside provider: which
second step each way in asks for, and that going back, a second tab, another browser or a page asked for by address ends
nowhere without it. Every test runs on two realms: today's file as imported, and the earlier file brought up to date by
`infra/keycloak/apply_signin.py`. By hand, about 7 minutes, needs Docker:

```sh
cd services && AGORA_LIVE_SIGNIN=1 .venv/bin/pytest tests/live -k signin -q -p no:warnings
```

Run it after changing the realm file, the script, the sign-in theme or the Keycloak version (`AGORA_KEYCLOAK_IMAGE=...` for
another one). `tests/account/test_signin_rules_config.py` checks the same rules in the file itself, in every run.

## Looking at the screens

`web/e2e/visual.mock.mjs` is a tool for design work, not a check any job runs. Against a mock-mode web app it opens the
main screens at 360, 768, 1280 and 1680 px in the three themes, saves a picture of each and reports sideways scroll,
controls past the edge, broken or cut-off labels, text contrast under WCAG AA, more than one big empty state, text that
is too small or too tight, and touch targets under 44 px:

```bash
cd web && NEXT_PUBLIC_API_MOCK=1 npx next dev -p 3100
AGORA_SMOKE_WEB_URL=http://localhost:3100 AGORA_VISUAL_SHOTS=/tmp/shots node e2e/visual.mock.mjs
```

`AGORA_VISUAL_ROUTES=home,chat`, `AGORA_VISUAL_WIDTHS=360` and `AGORA_VISUAL_THEMES=dark` narrow a run. Add
`?mock=firstday` to any address of the mock app to see it as a member on their first day.

## On a Mac

The same commands work on macOS with its own bash 3.2 and BSD tools; nothing GNU has to be installed. You need Python
3.12, the Node version above and, for the Postgres, compose, edge, container and live jobs, Docker Desktop (or another
Docker with `docker compose`). The CI job `mac` runs `portable`, `lint`, `services-sqlite`, the web checks and the
host log-cleanup test on macOS runners with `/bin/bash`; the jobs that need Docker run in CI on Linux only, because
hosted macOS runners have no Docker. Server-side scripts (`infra/deploy/`, `infra/workspace-*`, the backup timers)
are for Linux. New scripts: keep `scripts/ci_local.sh portable` green.

## Settings

- `CI_PY`: folder with the Python tools (default `services/.venv/bin`). The script always puts this checkout's
  `services/` first on `PYTHONPATH`, so a venv installed from another checkout still tests this one.
- `CI_PG_URL`: use an existing Postgres 16 + pgvector server (superuser, no database part, e.g.
  `postgresql+psycopg://postgres:pg@localhost:5432`). Unset (the default, also in GitHub Actions), the script starts its
  own throwaway `pgvector/pgvector:pg16` container (`agora-ci-pg-<prefix>`, port `CI_PG_PORT`=55434) with its data on
  tmpfs and fsync off. That is for test speed only: the suite resets every table before each test, and on a durable,
  shared server that took ~10 s per test (measured 2026-12-07: `tests/anomaly` 147 s on the shared server vs 22 s here).
- `CI_PG_PREFIX`: prefix of the databases the script drops and recreates (`<prefix>_s1..N`, `<prefix>_conc`,
  `<prefix>_mig`). Default `ci`. Never point it at names you care about.
- `CI_PARALLEL` (4), `CI_LOGS` (`/tmp/agora-ci`: one log and exit code per folder and backend), `FLUTTER`.

## Python dependencies (reproducible builds)

`services/pyproject.toml` lists what Agora needs; the locks pin every package and its hashes, compiled by `uv pip compile
--universal --python-version 3.12` (the Docker base image's Python):

- `requirements.lock` (runtime), `requirements-embeddings.lock`, `requirements-embeddings-bitcoin.lock` (runtime + the
  `EXTRAS` the deployments build; `services/Dockerfile` picks `requirements-<extras>.lock` and fails if it is missing),
- `requirements-dev.lock` (runtime + dev: CI and local venvs),
- `requirements-build.lock` (setuptools, the build backend for installing Agora itself with `--no-build-isolation`).

Install a dev venv: `pip install --require-hashes -r requirements-dev.lock && pip install --no-deps -e .`.
After changing dependencies in `pyproject.toml`, run `scripts/ci_local.sh lock` (needs `uv`) and commit the locks; the
`lock-check` job fails otherwise. To move a pinned version, delete its lines from the locks and run `lock` again, or run
`uv pip compile ... --upgrade-package <name>`.

## Walking the switched-off AI features

`scripts/hidden_ai.sh` starts the API (every module on, SQLite, fake chat and AI) and the web app, then
`web/e2e/hidden-ai.local.mjs` walks My AI, drafts, pre-screen, study rooms, the group assistant, bots, "connect your AI"
(official MCP SDK through the consent screen) and signed skills in Chromium, with phone and desktop screenshots. Nothing
leaves the machine. Needs are listed at the top of the script. Not part of CI. `AGORA_WALK_ONLY=<regex>` runs some steps.

## Flutter

`mobile/` follows Flutter's main channel and `mobile/pubspec.yaml` names the framework commit. CI checks out exactly that
commit; locally:

```sh
git clone --filter=blob:none --no-checkout https://github.com/flutter/flutter.git ~/flutter
git -C ~/flutter checkout <commit from mobile/pubspec.yaml>
FLUTTER=~/flutter/bin/flutter scripts/ci_local.sh flutter
```

The blobless clone keeps the tags Flutter derives its version from; a `--depth 1` clone reports version 0.0.0 and
`pub get` refuses the pubspec's SDK floor.

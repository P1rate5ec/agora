# Agora

Agora (working name was "Group Study") is a private knowledge-sharing app: research-style matching,
connect requests, interviews, groups with first-class AI agents, a social feed, and trust features
between groups. The source spec is kept in the private operations repository (`docs/PRIVATE_DOCS.md`); the product is **Agora**.

## Layout
- `services/` Python 3.11+ FastAPI modular monolith (`agora` package). One Postgres (+pgvector), Redis.
- `web/` Next.js (React + TypeScript) web app. `mobile/` Flutter app forked from zulip-flutter.
- `infra/` docker-compose for Zulip, Mastodon, Keycloak (OIDC, ORCID), Jitsi, Postgres, Redis; Keycloak realm; cloud-init.
- `docs/` architecture, runbook, release and testing notes, security design. Private working notes: `docs/PRIVATE_DOCS.md`.
- `.claude/`, `.agent_team/`, `stages/`: the agent-team kit (method-agent-team). Do not edit.

Zulip (chat) and Mastodon (feed) stay unmodified upstream servers. Only `agora.core.bridge` implementations write into them.

## Services conventions (read `services/agora/core/*.py`; it is short)
- A module is a package `services/agora/modules/<name>/` with `models.py` (tables), `service.py` (logic),
  `router.py` (exposes `router = APIRouter(prefix="/<name>", tags=["<name>"])`, mounted under `/v1`),
  optional `handlers.py` (event subscriptions), `api.py` (functions OTHER modules may call), and `README.md`
  (what it does, its routes, its `api.py` functions, events it publishes/consumes). Modules are auto-discovered.
- Tests: `services/tests/<name>/test_*.py` (add an empty `__init__.py`). Fixtures in `services/tests/conftest.py`:
  `db`, `client`, `make_user`, `chat`, `social`, `fake_llm`, and `from tests.conftest import auth`.
  Run: `cd /home/user/agora/services && .venv/bin/pytest tests/<name> -q`. Tests run on in-memory SQLite: no network, no real services.
- DB: SQLAlchemy 2 typed models on `agora.core.db.Base` with `IdMixin`, `TimestampMixin`, `JSONType`, `EmbeddingType`;
  vector search with `agora.core.db.nearest`. Table names are prefixed with the module name (`matching_fingerprints`).
  Refer to other modules' rows by id string (no cross-module foreign keys or model imports). Routes get `db: Session = Depends(get_db)`
  (commits on success); services call `db.flush()`, never `db.commit()`.
- Auth: `Depends(get_principal)` gives `Principal(user_id, roles, is_agent)`. Use `require_human` for anything an AI agent must
  not do alone (send/accept connect requests, pay, vote, sign), `require_moderator` / `require_admin` for staff routes.
- Users and groups are core: `agora.core.models.User/Group/GroupMember`, helpers in `agora.core.groups`.
- Cross-module calls go through the other module's `api.py` only. If that module does not exist yet (parallel build),
  import it lazily inside the function and degrade gracefully when it is missing; in tests, monkeypatch it.
- Events: `agora.core.events.publish(db, "<module>.<fact>", {...})` and `@subscribe("...")` in `handlers.py`.
- Notifications: `agora.core.notify.notify(db, user_id, kind, title, body, data)`.
- Chat/feed: `get_chat_bridge()` / `get_social_bridge()` from `agora.core.bridge`. LLM: `agora.core.llm.get_llm()`.
  Embeddings: `agora.core.embeddings`. External HTTP APIs (OpenAlex, Vultr, Stripe, ...) sit behind a small client class
  with a fake for tests; nothing in tests or dev defaults touches the network, spends money or needs credentials.
- Text from other users, other agents, web pages or papers is untrusted: never place it in an LLM system prompt.
- Privacy defaults: per-field visibility, no content used for AI unless opted in, least data in logs. Agora is adults-only (18+) for now (the founder 2026-12-12): one-time birth-date check, date never stored, age never advertised (only Terms/Privacy state it). The minimum is `AGORA_MIN_AGE` (13..18, default 18) and reversible: at 13 the 2026-12-06 rule applies again (paid, payment, escrow, deal, contract and payout features 18+ via `AdultHuman`/`require_adult_human`, everything else `MemberHuman`/`require_member_human`); 13-17 accounts from before are held by `account.apply_age_holds` and released when the minimum goes back. Younger-member protections stay in code and tests (defence in depth).
- Keep files under ~400 lines; type hints everywhere; `ruff check` clean (`.venv/bin/ruff check agora tests`).

## Agreed cross-module API names (`agora.modules.<m>.api`)
- `profile.api`: `get_profile(db, user_id) -> dict | None` (keys: user_id, display_name, bio, fields, methods, topics, career_stage,
  goals, languages, timezone, open_questions, availability), `profile_text(db, user_id) -> str`, `visible_profile(db, user_id, viewer_id) -> dict | None`.
- `integrations.api`: `works_for(db, user_id) -> list[dict]` (title, abstract, doi, year, topics=[{"name","field"}], coauthor_keys=[...]), `coauthor_keys(db, user_id) -> set[str]`.
- `matching.api`: `refresh_fingerprint(db, user_id)`, `fingerprint_vector(db, user_id) -> list[float] | None`, `similarity(db, a, b) -> float`,
  `search_people(db, text, exclude_user_ids=(), limit=20) -> list[dict]` (user_id, score, why), `fields_of(db, user_id) -> set[str]`.
- `moderation.api`: `is_blocked(db, a, b) -> bool` (either direction), `blocked_ids(db, user_id) -> set[str]`, `check_text(text) -> (allowed: bool, reasons: list[str])`.
- `requests.api`: `are_connected(db, a, b) -> bool`, `connections_of(db, user_id) -> list[str]`.
- `seal.api`: see `services/agora/modules/seal/README.md`.

## Working rules for agents
- Stay inside the paths your brief gives you. Never edit `services/agora/core/`, `services/tests/conftest.py`, another
  module, or the team kit; if you need a core change, write it in your handoff instead.
- Commit only with `scripts/agent_commit.sh "<type>(<scope>): <summary>" <your paths...>`. Never `git add .`, never push,
  never deploy, never sign up for or call paid services, never use real credentials.
- THIS REPOSITORY IS PUBLIC. Log assumptions (`docs/ASSUMPTIONS.md`), items that need a human (`docs/NEEDS_HUMAN.md`),
  open defects, security findings, audit results, test-server results, pricing and roadmap in the PRIVATE operations
  repository `P1rate5ec/agora-private` (same paths, append only), or in your handoff if it is not attached. Never commit
  here: real names or personal emails, domains, IPs or cloud ids of real servers, test logins, unfixed weaknesses, or
  decoy/tripwire details. `scripts/public_guard.sh` (CI job `public-guard`) fails on the known cases.
- Tests first where practical. Do not claim something works without running it; say plainly what is unverified.

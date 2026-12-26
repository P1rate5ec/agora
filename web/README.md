# Agora web app

Next.js 16 (App Router) + React 19 + TypeScript (strict). Feed, Discover, Requests, Chats & groups (deep links into
the Zulip web app), Notifications, Profile, Settings and a moderation queue. Plain CSS design system in
`src/app/globals.css` (tokens, light/dark via `prefers-color-scheme` or `data-theme`).

## Run

```bash
cd web
npm install
cp .env.example .env.local      # defaults: mock API + dev auth, no backend needed
npm run dev                     # http://localhost:3000 (the Keycloak client allows this origin)
npm test                        # Vitest + Testing Library
npm run lint && npm run build
```

Against the real API: `NEXT_PUBLIC_API_MOCK=0`, `NEXT_PUBLIC_DEV_AUTH=1`, and run the API with `AGORA_DEV_AUTH=true`.
Sign in with any user id; requests carry `Authorization: Bearer dev:<user_id>`.

Against the real API with Keycloak and the real chat/feed engines (live-local harness): `scripts/live_web.sh` builds and
starts the app with mock and dev auth off, and `web/e2e/mvp.live.mjs` walks the MVP loop in Chromium as two members
(see `docs/RUNBOOK.md`, "Web app against the real API"). Not part of `npm test`; it skips without its env vars.

## Environment variables

| Var | Default | Meaning |
| --- | --- | --- |
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` | Agora API; client calls `<url>/v1/...` |
| `NEXT_PUBLIC_API_MOCK` | off | `1` = in-memory fixtures (`src/lib/api/mock/`), no network |
| `NEXT_PUBLIC_DEV_AUTH` | off | `1` = dev sign-in form, `Bearer dev:<user_id>`. Never in production |
| `NEXT_PUBLIC_OIDC_ISSUER` | `http://localhost:8080/realms/agora` | Keycloak realm issuer |
| `NEXT_PUBLIC_OIDC_CLIENT_ID` | `agora-web` | Public OIDC client (PKCE, no secret) |
| `NEXT_PUBLIC_CHAT_URL` (or `NEXT_PUBLIC_ZULIP_URL`) | `http://localhost:9991` | Zulip web app for chat deep links |
| `NEXT_PUBLIC_SOCIAL_URL` (or `NEXT_PUBLIC_MASTODON_URL`) | `http://localhost:3001` | Mastodon (composer link, direct client) |

These are read **at request time** by the root layout (`src/app/RuntimeConfig.tsx`) and injected as
`window.__AGORA_CONFIG__`, so the Docker image (`web/Dockerfile`, port 3000) picks up the env vars set in
`infra/docker-compose.yml` without a rebuild. Build-time values are the fallback. Only public values belong here.

With mock on and dev auth off, the app signs you in as the fixture user `u_ada` (a moderator) automatically.

## Auth

`src/lib/auth/`: OIDC Authorization Code + PKCE (S256) against Keycloak (`/protocol/openid-connect/{auth,token,logout}`),
redirect URI `<origin>/auth/callback`, `kc_idp_hint=orcid` for the ORCID button. Tokens are kept in `sessionStorage`.
After sign-in the shell calls `GET /v1/account/me`; if `age_confirmed` is false it shows the one-time age check (date of birth, `POST /account/confirm-age`), if
`onboarded` is false it sends you to `/onboarding`. The Keycloak client `agora-web` must allow that redirect URI and
web origin (see `infra/` when it exists).

## API client (`src/lib/api/`)

One file per backend module: `account`, `profile`, `integrations`, `matching`, `requests`, `moderation`, `feed`,
`notifications`, `groups`, `bots`, `agents`, `vault`, `escrow`, `frontdesk`, `secondopinion`, plus `mastodon` (direct
Mastodon REST) and `tools` (generic client for registry-driven screens). `http.ts` is the transport
(JSON, bearer token, `ApiError(status, message, detail)`), and routes to the mock router when mock mode is on.

Every call is checked against the API's schema (`src/lib/__tests__/client-routes.test.ts`). Client functions adapt wire shapes
to what screens need (e.g. `account.me()` merges `/account/me` + `/profile/me` onboarding state + token roles;
`requests.*` resolves user ids to names via `/profile/{id}`; list endpoints that return `{items}` are unwrapped).
Routes used:

- account: `GET|POST /account/feed/link` (Connect your feed: status, and the address to open; the browser comes back to `/?feed=linked|error&reason=...`, which the root page forwards to Settings), `GET /account/me`, `POST /account/confirm-age {birth_date}` (`/confirm-adult` only reports the derived status), `POST /account/export`, `DELETE /account/me`
- profile: `GET|PATCH /profile/me`, `GET /profile/{id}`, `GET|PUT /profile/onboarding {step, data, skip}`, `GET /profile/taxonomy`.
  UI onboarding steps map to API steps basics/research/goals/open; visibility is saved with `PATCH /profile/me`.
- integrations: `POST /integrations/{orcid|openalex}/connect {consent: true}`, `POST /integrations/{source}/sync`, `GET /integrations/works`
- matching: `GET /matching/suggestions`, `POST /matching/suggestions/{id}/save|skip`, `GET /matching/collision/current`, `POST /matching/collision/opt-in|opt-out`
- requests: `GET /requests/incoming|outgoing`, `POST /requests`, `POST /requests/{id}/accept|decline|withdraw`, `GET /requests/connections`
- moderation: `POST|DELETE /moderation/blocks/{user_id}`, `GET /moderation/blocks`, `POST /moderation/reports`, `GET /moderation/queue`, `POST /moderation/queue/{id}/resolve`
- feed: `GET /feed/home` (API proxies Mastodon and drops blocked authors), `GET /feed/for-you`, `GET /feed/suggestions`
- notifications: `GET /notifications`, `POST /notifications/{id}/read`, `POST /notifications/read-all`, `GET|PUT /notifications/preferences`
- groups: `GET|POST /groups`, `GET /groups/{id}`, `GET /groups/{id}/members`, `PUT /groups/{id}/ai-policy {ai_policy}`,
  `GET /groups/invites/mine`, `POST /groups/invites/{id}/accept|decline`, `POST /groups/{id}/invites {user_id}`,
  `POST|GET /groups/{id}/join-requests`, `POST /groups/{id}/join-requests/{rid}/approve|decline`, `POST /groups/{id}/leave`
- bots: `GET /bots/groups/{group_id}`; agents: `GET|PUT /agents/settings`
- `mastodon.ts`: direct `GET <SOCIAL_URL>/api/v1/timelines/home` (not used by screens; Home goes through `/v1/feed/home` so blocks apply).

Remaining `// TODO(reconcile)` gaps: no route for another user's works (profile pages show papers only for yourself);
`groups.describe()` does not expose the Zulip channel and `/requests/connections` has no DM narrow (chat links fall
back to the Zulip inbox); no per-user statuses route (profile "Posts" filters the home timeline by author).

Adding a route: add a function to the module file and, for mock mode, a line in `src/lib/api/mock/router.ts`.

## Routes and nav

`src/lib/nav.ts`: `MAIN_NAV` = MVP tabs; `TOOL_NAV` = every feature tool grouped as Discover, Groups, Research tools,
Trust and deals, AI, Publishing, Settings, built from the **feature registry** `src/lib/features.ts` (+
`src/lib/features-wave2.ts`). `/tools` is a searchable "All tools" page. Signed-in screens live under the `(app)`
route group (`AppShell`: auth guard, nav).

- **Adding a tool to the product** (one a week): give it an entry in `src/lib/toolIntros.ts` (what it is, when to use it; a
  test fails without one). That one text is the line in `/tools`, the first-visit card under its title and the "New in
  Agora" card on Home. "New" is decided on the device (`src/lib/newTools.ts`): on now, not there at the last look, not
  opened, at most 14 days old. The first look on a device is the baseline, so a new member sees nothing marked new.
- **Generic screens**: `src/app/(app)/[feature]` renders any registry entry with `FeatureScreen`
  (`src/components/FeatureScreen.tsx`): per section a list (GET), an optional create form (POST) and per-item actions;
  group-scoped features get a group picker (`{group_id}` in paths). Loading, empty and error states, the feature's
  notices (not legal advice / not a patent / sandbox payments / AI-labelled). The top bar says "Mock data" in mock mode. Generic client: `src/lib/api/tools.ts`; generic mock: `src/lib/api/mock/generic.ts` (seeded lists, creates
  append, actions record a status).
- **Feature flags**: entries with `flagged: true` are probed at sign-in; a `/v1/...` 404 `{"detail": "feature not
  enabled"}` hides the nav item and the screen says "not enabled".
- **Own screens**: almost every feature has its own folder under `src/app/(app)` and `custom: true` in the registry. Their registry
  `sections`, where present, are never drawn: they are sample requests for the contract tests and the flag probe.
- Field types beyond text/select/list: `file-sha256` (SHA-256 of a chosen file, computed in the browser; with
  `encryptKeyField` the file is AES-GCM encrypted first and the key goes in that field), `json`, `group` (one of my
  groups), `admin-key` (X25519 public key, generated in the browser or pasted), `optionsFrom` (select options from a
  GET, e.g. the workspace catalog), `wrapKey`; `create.method: "PUT"` for upserts. Code: `src/components/FormFields.tsx`,
  `src/lib/browserCrypto.ts`.
- Adding a feature: add an entry to the registry (paths from the module's `router.py`, enums from its `service.py`);
  add mock seeds in `mock/generic.ts` if the list should not start empty. Then run the **contract check**:
  `npm run openapi` (regenerates `src/lib/__tests__/fixtures/openapi.json` from `services/`), `npx vitest run -u
  src/lib/__tests__/contract.test.ts` (validates every form payload, select option, list query and action body
  against the OpenAPI schema and rewrites `fixtures/registry-requests.json`), then `cd ../services &&
  .venv/bin/pytest tests/webcontract -q` (replays every request against the real app, so enums checked in
  `service.py` are covered too). Without `-u` the vitest check fails when the registry changed and the replay
  fixture was not regenerated.
- Live check of the registry screens: `scripts/live_forms.sh` (see `web/e2e/forms.live.mjs`).

### Feature table

| Feature | Group | Pages | Backend module | Screens |
| --- | --- | --- | --- | --- |
| Idea Vault | Trust and deals | `/vault` | `vault` | own: `components/vault` |
| Seals | Trust and deals | `/seals`, `/seals/[id]` | `seal` | own: `components/seals` |
| IP registry | Trust and deals | `/ip-registry`, `/ip-registry/records/[id]`, `/ip-registry/records/[id]/certificate`, `/ip-registry/titles/[id]`, `/ip-registry/titles/[id]/certificate` | `ipregistry` | own: `components/ipregistry` |
| Missing Piece | Research tools | `/missing-piece`, `/missing-piece/[id]`, `/missing-piece/new` | `missingpiece` | own: `components/missingpiece` |
| Opportunities | Discover | `/opportunities` | `missingpiece` | own: `components/missingpiece` |
| Replicate This | Research tools | `/replicate`, `/replicate/[id]` | `missingpiece` | own: `components/missingpiece` |
| Contribution ledger | Groups | `/ledger`, `/ledger/agreements/[id]` | `ledger` | own: `components/ledger` |
| Governance | Groups | `/governance` | `governance` | own: `components/governance` |
| Dead ends | Research tools | `/dead-ends` | `feed` | own: `components/deadends` |
| Paper Rooms | Research tools | `/paper-rooms`, `/paper-rooms/[id]`, `/paper-rooms/clubs/[id]`, `/paper-rooms/map/[groupId]` | `paperrooms` | own: `components/paperrooms` |
| My AI | AI | `/agents`, `/agents/rooms`, `/agents/rooms/[roomId]` | `agents` | own: `components/agents` |
| Group AI assistant | AI | `/group-assistant` | `agents` | own: `components/agents` |
| Bots | Groups | `/bots`, `/bots/[botId]` | `bots` | own: `components/bots` |
| Wallet and split plans | Trust and deals | `/payments`, `/payments/practice/[ref]`, `/payments/return` | `payments` | own: `components/payments` |
| Workspaces | Groups | `/workspaces` | `workspaces` | own: `components/collab/workspaces` |
| Deals | Trust and deals | `/escrow`, `/escrow/[dealId]`, `/escrow/practice/[dealId]` | `escrow` | own: `components/escrow` |
| Assists | Discover | `/assists`, `/assists/[id]` | `assists` | own: `components/collab/assists` |
| Blind Spot Report | Discover | `/rosetta` | `rosetta` | own: `components/rosetta` |
| Neutral Ground | Trust and deals | `/neutral-ground` | `neutralground` | own: `components/collab/neutral-ground`, feature flag |
| Signed Skills | AI | `/signed-skills`, `/signed-skills/[id]`, `/signed-skills/new` | `signedskills` | own: `components/skills`, feature flag |
| Has Anyone Tried This | Research tools | `/has-anyone-tried` | `tally` | own: `components/collab/has-anyone-tried`, feature flag |
| Front Desk | Publishing | `/front-desk` | `frontdesk` | own: `components/frontdesk` |
| Second Opinion | AI | `/second-opinion`, `/second-opinion/[id]` | `secondopinion` | own: `components/secondopinion` |
| Cold Read | Publishing | `/cold-read` | `coldread` | own: `components/coldread` |
| Favor Loops | Discover | `/favor-loops` | `favorloops` | own: `components/collab/favor-loops` |
| Anomaly Drawer | Research tools | `/anomaly-drawer`, `/anomaly-drawer/[id]`, `/anomaly-drawer/[id]/edit`, `/anomaly-drawer/matches/[id]`, `/anomaly-drawer/new` | `anomaly` | own: `components/anomaly` |
| Grant Shelf | Research tools | `/grant-shelf` | `grantshelf` | own: `components/vault`, `components/grantshelf`, feature flag |
| Many Hands | Research tools | `/many-hands`, `/many-hands/[id]` | `manyhands` | own: `components/collab/many-hands` |
| Settle It | Trust and deals | `/settle-it`, `/settle-it/[id]`, `/settle-it/records/[id]` | `settleit` | own: `components/settleit` |
| Pro-Am Bridge | Discover | `/pro-am` | `proam` | own: `components/collab/pro-am` |
| Over My Shoulder | Research tools | `/over-my-shoulder` | `overmyshoulder` | own: `components/oms` |
| Outside Ear | Discover | `/outside-ear`, `/outside-ear/[id]` | `outsideear` | own: `components/outsideear` |
| Two-Way References | Trust and deals | `/references`, `/references/conversations/[id]`, `/references/labs/[id]`, `/references/reports` | `labrefs` | own: `components/labrefs`, feature flag |
| Folklore File | Research tools | `/folklore` | `folklore` | own: `components/folklore`, feature flag |
| Race Radar | Research tools | `/race-radar` | `raceradar` | own: `components/raceradar` |
| Unfinished Business | Research tools | `/unfinished-business`, `/unfinished-business/interviews/[id]` | `handover` | own: `components/handover` |
| Who Has This Data | Research tools | `/who-has-this-data` | `datafinder` | own: `components/datafinder` |
| Forgetful Referee | Trust and deals | `/forgetful-referee`, `/forgetful-referee/[id]` | `referee` | own: `components/trustchecks`, `components/referee` |
| Traveling Analysis | Research tools | `/traveling-analysis`, `/traveling-analysis/[id]` | `travelinganalysis` | own: `components/trustchecks`, `components/traveling` |
| House Exam | AI | `/house-exam`, `/house-exam/[id]` | `houseexam` | own: `components/houseexam` |
| Score | AI | `/score`, `/score/[id]` | `score` | own: `components/trustchecks`, `components/score` |
| Field Verdict | AI | `/field-verdict` | `fieldverdict` | own: `components/fieldverdict` |
| Fine-tuning labs | AI | `/fine-tuning-labs`, `/fine-tuning-labs/[id]` | `ftlabs` | own: `components/ftlabs` |
| Agent Passport | AI | `/agent-passport` | `passport` | own: `components/collab/agent-passport` |
| AI access keys | AI | `/own-agent` | `byoagent` | own: `components/connectai` |
| Pilot Match | Research tools | `/pilot-match`, `/pilot-match/[id]`, `/pilot-match/invites/[id]`, `/pilot-match/new` | `pilotmatch` | own: `components/missingpiece`, `components/pilotmatch` |
| Co-op Model | AI | `/co-op-model` | `coopmodel` | own: `components/collab/co-op-model`, feature flag |
| Near-Miss Exchange | AI | `/near-miss` | `nearmiss` | own: `components/nearmiss` |
| Outside Testers | AI | `/outside-testers`, `/outside-testers/[id]`, `/outside-testers/new` | `outsidetesters` | own: `components/outsidetesters`, feature flag |
| Publishing | Publishing | `/publishing`, `/publishing/[id]`, `/publishing/journals/[id]`, `/publishing/journals/[id]/papers/[sid]`, `/publishing/reviews/[id]` | `publishing` | own: `components/publishing`, feature flag |
| The Making Of | Publishing | `/making-of`, `/making-of/[id]` | `makingof` | own: `components/makingof` |
| Look Then Pay | Trust and deals | `/look-then-pay`, `/look-then-pay/[id]`, `/look-then-pay/[id]/edit`, `/look-then-pay/new`, `/look-then-pay/purchases/[id]` | `lookthenpay` | own: `components/lookthenpay`, feature flag |
| Blind Validation | Trust and deals | `/blind-validation`, `/blind-validation/[id]` | `blindvalidation` | own: `components/blindvalidation`, feature flag |
| If We Vanish | Trust and deals | `/if-we-vanish` | `ifwevanish` | own: `components/collab/if-we-vanish`, feature flag |
| Clean Title | Trust and deals | `/clean-title`, `/clean-title/[id]` | `cleantitle` | own: `components/cleantitle`, feature flag |
| Human Hand Record | Trust and deals | `/human-hand`, `/human-hand/[id]`, `/human-hand/verify` | `humanhand` | own: `components/humanhand`, feature flag |
| Rulebooks | Groups | `/rulebooks` | `rulebooks` | own: `components/collab/rulebooks`, feature flag |
| Tickles | Groups | `/tickles`, `/tickles/[id]` | `tickles` | own: `components/tickles` |
| Idea Market | Trust and deals | `/idea-market`, `/idea-market/[id]`, `/idea-market/[id]/edit`, `/idea-market/matches/[id]`, `/idea-market/new` | `ideamarket` | own: `components/ideamarket`, feature flag |

59 registry features, all with their own screens. `src/lib/__tests__/readme-table.test.ts` fails when this table and the registry or the page folders disagree. Which of them members see is the server's decision (`GET /v1/features`, docs/RELEASE.md).

The same modules also appear outside their own pages:

| Where | What | Module |
| --- | --- | --- |
| `/desk/[slug]` | a paper's public Front Desk (outside the auth shell, server-rendered, indexable; mock slug `soil-fungi-2026`) | `frontdesk` |
| groups, paper rooms, My AI, Front Desk | the "Get a second opinion" button (`SecondOpinionButton`) | `secondopinion` |
| `/profile/[userId]` | accepted assists | `assists` |
| `/home`, last onboarding step | Blind Spot Report card (hidden when it cannot load) | `rosetta` |
| `/tools` | searchable list of everything the member may use | - |

How it is checked: `src/lib/__tests__/client-routes.test.ts` reads every API call out of the source and requires a matching route in the
API's schema, and an answer from exactly one feature's mock; `contract.test.ts` and its neighbours check request bodies against the schema;
`services/tests/webcontract` replays the registry's sample requests against the real API.

### Idea Vault (`/vault`)

`src/lib/vault/crypto.ts` implements `agora-vault/v1` (services/agora/modules/vault/README.md) with WebCrypto only:
X25519 identity key generated in the browser; entry key K (32 random bytes); AES-256-GCM content with
aad `agora-vault/v1|content`; title in `encrypted_meta` (aad `agora-vault/v1|meta`); K wrapped per recipient with an
ephemeral X25519 key, HKDF-SHA256 (salt `E||R`, info `agora-vault/v1|wrap`) and AES-256-GCM (aad `E||R`). The private
key is kept in IndexedDB passphrase-wrapped (PBKDF2-SHA256, 600k iterations for new keys, the count is stored with each)
and sealed with the device key; unlocked it is a non-extractable key in memory. A replaced key is kept as an earlier key,
and entries locked to it are re-wrapped to the current one. `src/lib/vault/entries.ts`: files (name and type travel in
`encrypted_meta`), what may be previewed, the sealed-value check, and proof files (`agora-vault-proof/v1`: the seal
bundle **plus the entry's salt**, without which nobody can check the content later). Screens: note or file, open, share
(safety number, time limit), who opened it, proof, check a proof, shared with me (watermark: a reminder, not a lock).
Recovery backups and shares are bound to the Agora member id, not to the sign-in id (older backups still open).
Tests: `src/lib/vault/__tests__/crypto.test.ts` uses vectors generated from the Python reference
(`cd services && PYTHONPATH=. .venv/bin/python ../web/scripts/gen_vault_vectors.py > ../web/src/lib/vault/__tests__/vectors.json`):
the web client unwraps the Python envelope, decrypts content and meta, matches the sha256 and rejects tampering.
Needs a security review before launch (same as the backend); multi-device key sync is not built.

### Grant Shelf (`/grant-shelf`)

Reuses the vault's crypto, key panel and content view (`src/components/grantshelf`). Lender: describe, tick the redaction
checklist, paste text, encrypt and upload; approve by wrapping the text's key to the borrower's key, whose fingerprint is
computed here. Borrower: search, ask, accept the terms, read with the watermark, return, thank. Texts only: a PDF or Word
file cannot be shown view-only here and can carry the author's name.

### Escrow Deal Card (`/escrow/[dealId]`)

One screen with parties (and who signed), deliverable, check, price and fee, licence, named arbiter, milestones, state
and the actions your role can take in that state (propose, sign, fund (sandbox), start, deliver, approve and release,
cancel, dispute). Shows the backend's notice: Agora never holds funds, card = payment on acceptance, not legal advice.

## Getting in (`/invite`, the join step, `/waitlist-staff`)

`/invite#code=...` (from the invite e-mail) reads the code from the fragment, removes it from the address bar, checks it
without using it up and keeps it in localStorage for at most two days (`src/lib/auth/invite.ts`), because confirming an
e-mail address can open a new tab. `src/components/entry/JoinStep.tsx` is the one-time step after sign-in: the invite
while Agora is invite-only, the date of birth, and accepting the Terms and the Privacy policy, in one call. `DoorCard`
shows invite-only, paused and full, with a way out (sign out, or remove the account just made). `TermsNotice` asks a
member once when a new version is out and blocks nothing. A `/join/[groupId]` link opened without an account says that
it is not an invite, and is opened again after joining.

In mock mode `?mockDoor=invite_only|paused|full` (`off` clears) makes the fixture person a newcomer, and
`?mockTerms=changed` shows the notice; any well-formed code works except one starting with `00000`. Walk:
`e2e/invite.mock.mjs`. When the "updated" date of `src/content/legal/terms.ts` or `privacy.ts` changes, change `CURRENT` in
`services/agora/modules/account/terms.py` too (`src/lib/__tests__/legal-version.test.ts` fails otherwise).

## Limits

- Mock mode signs in as `u_ada:moderator`; the mock does not enforce permissions beyond a few checks, so a screen that works in the
  preview still needs a live walk (`web/e2e/*.live.mjs`, docs/TESTING.md).
- Chat is reached by links and the embedded view; "Write a post" uses Agora's own composer.
- Member-facing text says chat, feed, post; never an engine name (`src/lib/__tests__/engine-names.test.ts`).

### Discovery live walk (hidden features against a real API)

`web/e2e/discovery.live.mjs` (flows in `web/e2e/discovery/`) walks the hidden features in Chromium at 390 px and
1280 px with seeded, made-up members, on Mac or Linux. It needs a throwaway Postgres with pgvector whose database name
contains `walk` (it is emptied before each width). Start, from the repository root, with
`AGORA_DEV_AUTH=1 AGORA_FEATURES_ENABLED=all AGORA_FLAG_GRANTSHELF=1 AGORA_FLAG_LABREFS=1`, `AGORA_DATABASE_URL`,
`AGORA_PUBLIC_BASE_URL=http://localhost:8120`, `AGORA_CORS_ORIGINS=http://localhost:3120` and
`AGORA_ANON_RATE_LIMIT_PER_MINUTE=0`: `(cd services && .venv/bin/alembic upgrade head)`, then
`services/.venv/bin/python scripts/discovery_api.py 8120` (the API plus a paper index for the made-up DOIs and a
stand-in for the AI model that writes one Front Desk draft), and in
`web/` `NEXT_PUBLIC_API_MOCK=0 NEXT_PUBLIC_DEV_AUTH=1 NEXT_PUBLIC_API_URL=http://localhost:8120 npx next dev --webpack -p 3120`.
Run `AGORA_LIVE_WEB_URL=http://localhost:3120 AGORA_LIVE_API_URL=http://localhost:8120 node web/e2e/discovery.live.mjs`
with the same `AGORA_DATABASE_URL` (`scripts/discovery_seed.py` seeds and runs worker jobs). It skips without those
three variables, exits with the number of failed checks, takes about 20 minutes, and writes screenshots and
`results.json` to `AGORA_LIVE_WEB_SHOTS` (default `/tmp/agora-discovery`). `AGORA_DISCOVERY_FLOWS=missing,desk` and
`AGORA_DISCOVERY_WIDTHS=phone` narrow a run. `more` (endings and invitations, three teams in Near-Miss) and `recovery`
(vault recovery with trusted contacts, on a second browser) start from newly seeded members. `AGORA_DISCOVERY_THEME=dark`
walks in dark mode; `AGORA_DISCOVERY_TEXT=200` doubles every letter for the checks and screenshots. The report lists
sideways overflow, cut-off text, console errors and failed requests; "no vault key" and "no backup" (404) are expected.

### One feature alone (`scripts/feature_alone.sh <module>`)

Features are released one at a time, so each must work with every other hidden feature off. The script starts a
throwaway Postgres (Docker), one production build (used again until a source file changes) and, per module, the API with
the launch core, that module and what the manifest says it `requires`. `web/e2e/alone.live.mjs` (parts in
`web/e2e/alone/`) then checks: only this feature is added to navigation, All tools and search; its screens with nothing
in them and the core screens; its main action, done by the feature's own live walk (table `WALKS` in `registry.mjs`);
its screens again with that data, at 1280 px and 390 px; every background job once; and, switched off again, "Not
available yet", 404 from the API and no trace in the core screens. A screen fails on a 4xx or 5xx answer, a console
error, raw error text, a dead link, a link to or the name of a feature that is off, an empty state with no next step, a
button without a name or sideways scrolling. No accounts, keys or network; money features use the practice provider.
`scripts/feature_alone.sh all` walks every switched-off module and takes hours; `launch` checks the core with nothing
added. Settings are listed at the top of the script; `/tmp/agora-alone` has screenshots, server logs and
`results/<module>.json`. A new module needs a line in `WALKS`.

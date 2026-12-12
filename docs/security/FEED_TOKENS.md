# Feed engine tokens (audit Kimi M9, decided 2026-12-07)

**Decision.** The browser never talks to the feed engine (Mastodon) and never holds an engine token. Members see only
Agora and sign in once (Keycloak SSO). Every feed read and write goes through the Agora API (`/v1/feed/*`), which
uses a per-user engine token it keeps server-side.

## How a member's token comes to exist
1. The engine creates the member's account itself at their first sign-in through Keycloak (OIDC on the engine).
2. "Connect your feed" (web: `account.feedLink.start()`, API: `POST /v1/account/feed/link`) returns the engine's
   OAuth authorize URL for Agora's registered app (authorization code + PKCE S256, single-use `state` bound to the
   user, 10 min expiry). With SSO this is one consent click.
3. The engine redirects to `GET /v1/account/feed/callback`; the API exchanges the code, calls `verify_credentials`,
   checks the engine account's e-mail equals the Agora e-mail (both from Keycloak), and stores the token encrypted
   (`bridge_mastodon_tokens`, `DbTokenStore`). On a mismatch it revokes the token and stores nothing.
   Code: `services/agora/modules/account/feedlink.py`, `services/agora/modules/bridge/mastodon_client.py`.

## Least privilege in the web client
- `web/src/lib/api/mastodon.ts` no longer calls the engine; its `mastodon.homeTimeline` reads `/v1/feed/home`.
- `web/src/lib/api/http.ts` attaches the Agora bearer token only to the Agora API origin; a request to any other
  `baseUrl` goes out without it (tested in `lib/api/__tests__/http.test.ts`).
- The CSP `connect-src` no longer lists the engine origin (`lib/security/headers.ts`): the browser cannot fetch it.

## Not done here (backend, owned by the feed/bridge thread)
- DONE (feed/reconnect.py): a refused member token marks the link for reconnecting and the API answers feed_linked false (reads) or 409 feed_reconnect (writes); see feed README.
  state yet. Proposed: on an engine 401 for a user token, delete the stored token and report `feed_linked: false`
  so the web app shows "Connect your feed" again. Tests to add: expiry/revocation, cross-user isolation, engine outage.

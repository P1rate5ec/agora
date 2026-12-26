# Web client hardening (OPSEC P0-5, P0-2)

Scope: the Next.js app in `web/`. Findings: SEC-014 (vault key in localStorage, no CSP), SEC-015 (no security
headers), the AI-posting opt-in, and how group chat is labelled.

## What is done

### Content-Security-Policy with per-request nonces
- `web/src/proxy.ts` (Next.js 16 "proxy", which used to be called middleware) makes a fresh 128-bit nonce for every page request and sends
  the CSP built by `web/src/lib/security/headers.ts`. Next.js reads the nonce from the request's CSP header and puts
  it on its framework scripts, chunks and stylesheet links. Our only inline script (`RuntimeConfig.tsx`, the
  `window.__AGORA_CONFIG__` injection) reads it from the `x-nonce` request header.
- Production policy:
  - `script-src 'self' 'nonce-…' 'strict-dynamic'`: no `unsafe-inline`, no `unsafe-eval`, no host list.
  - `style-src` / `style-src-elem 'self' 'nonce-…'`. `style-src-attr 'unsafe-inline'` stays because React `style={…}`
    props become `style=""` attributes, which cannot carry a nonce. Style attributes cannot run script.
  - `object-src 'none'`, `base-uri 'none'`, `frame-ancestors 'none'`, `frame-src 'none'`, `form-action 'self'`.
    With `NEXT_PUBLIC_CHAT_EMBED=1`, `frame-src` names two origins: the chat server and the sign-in server (its silent
    redirect passes through the frame). The frame is sandboxed without top navigation, and its messages are accepted
    only from that window and the chat origin (`web/src/lib/chatFrame.ts`).
  - `connect-src 'self'` plus the origins of `NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_OIDC_ISSUER` and
    `NEXT_PUBLIC_SOCIAL_URL`, read at runtime (one image works for any domain). The chat app is only linked to or framed, so it is not in the list.
  - `img-src 'self' data: blob:`, `font-src 'self' data:`, `upgrade-insecure-requests` when every connect origin is https.
- `next dev` adds `'unsafe-eval'` (React needs it in dev) and allows inline `<style>` elements (HMR adds them without a nonce).
- Every page is rendered per request already (`RuntimeConfig` calls `connection()`), which nonces require.

### Other headers (every response, `next.config.ts` + proxy)
`Referrer-Policy: no-referrer`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
`Cross-Origin-Opener-Policy: same-origin`, `Cross-Origin-Resource-Policy: same-origin`,
`Permissions-Policy: camera=(), microphone=(), geolocation=(), payment=(), usb=(), serial=(), hid=(), midi=(), display-capture=()`
(video calls open Jitsi in a new tab, so no Agora page needs the camera or microphone. If calls are ever embedded,
allow them only on that route), and `Strict-Transport-Security: max-age=63072000; includeSubDomains` when
`NODE_ENV=production`. Caddy may set the same headers too. If it does, keep the two copies the same.

### Private keys out of localStorage
- New `web/src/lib/keystore/keystore.ts`: an IndexedDB store (`agora-keys`) with one AES-256-GCM **device key**
  created `extractable: false` and stored as a CryptoKey object. Secrets are sealed with it (AES-GCM, AAD = record
  name, so records cannot be swapped). `putCryptoKey` refuses extractable private keys.
- Vault (`web/src/lib/vault/crypto.ts`): the passphrase-wrapped identity (PBKDF2-SHA256 310k → AES-GCM) is now sealed
  again with the device key in IndexedDB. A legacy `localStorage["agora.vault.identity.<user>"]` is copied over on
  first load and deleted only after the sealed copy reads back. Unlocked X25519 private keys are held **non-extractable**
  (`importIdentity` and `toNonExtractable`), so page script can use them but cannot export them.
- Secure messages (`web/src/lib/securemsg/vault.ts`): an IndexedDB archive (`agora-securemsg`). A random archive key is
  wrapped by the member's passphrase (Argon2id, 64 MiB, 3 passes) and that record is sealed again with the device key.
  Keys, pinned contact keys and conversations are one sealed record; every message is its own sealed record under an
  opaque name. Readable without the passphrase, for someone who holds this browser profile: the account and device id, how
  many messages and conversations there are, their rough sizes and order, when messages arrived, and when disappearing
  ones end (so they can be erased while locked). Records from the older single-blob format are moved over at the first
  unlock and then deleted. After 15 minutes without input (the member can change it) the keys leave memory; unsent text is
  kept inside the sealed record. New keys are stored before the device is registered, so an interrupted set-up is
  finished at the next unlock. Set-up refuses to replace an archive that already exists in the browser, and stops before
  registering when the browser cannot store data (some private windows). Deleting the account offers to remove the
  archive, or removes it at once when the deletion is immediate. The message format and the rules for keys are in
  `web/src/lib/securemsg/envelope.ts` and `trust.ts`; the package for an outside reviewer is `SECUREMSG_REVIEW_PACKAGE.md`.
  Members read one text about what this protects and what it does not: `web/src/content/secureMessages.ts`, used by
  the Secure messages page and the help article. In short: no forward secrecy; the first contact relies on the server until safety
  numbers are compared; the server sees who writes to whom, when, and roughly how much, and can hold mail back; the
  web app itself comes from the server; no outside review yet.

### Group settings and chat labelling
- `groups.setAiPolicy` sends `confirm_post: true` only for `"post"`. The settings and new-group forms show reading and
  posting as two separate checkboxes. Posting can only be turned on after reading, and a warning shows when it is on.
  New groups start humans-only. The mock API refuses `"post"` without `confirm_post`, with a 422 like the server.
- Group chat is labelled "Private to the group — not end-to-end encrypted. Use Secure messages for sensitive work."
  on the chats list and on each group page (`ChatPrivacyNote`). The label never names the chat engine.

### Sessions across tabs, return paths and the vault key on sign-out (independent review R2-R10)
- Refresh tokens are single-use. A duplicated tab copies sessionStorage, so two tabs can hold the same one.
  `web/src/lib/auth/crossTab.ts`: refreshes run one at a time across tabs under a Web Lock (`agora.auth.refresh`). The
  tab that refreshed publishes `{prev, session}` on the same-origin BroadcastChannel `agora.auth`, and tabs still
  holding `prev` adopt the new tokens. A refused refresh first waits up to 1.5 s for tokens another tab published for
  the same token. It ends the session only if that session is still the current one. Without Web Locks, the channel
  is the only coordination.
- `useFeatures` keys on the member of the session state, which keeps the user id while a session is ended. So an
  expiry does not refetch into a 401 that would switch modules off under the "session ended" prompt, and the last
  feature set is kept.
- A fresh sign-in (vault key change, export, staff step-up) saves the current page first, and the export asks before
  leaving the page. The saved return path is read once and expires after 30 minutes, because it can hold a
  `/join/<invite token>`. Every page, `/join/*` included, is sent with `Referrer-Policy: no-referrer`.
- Vault key: the passphrase-wrapped key stays in this browser's IndexedDB across sign-out (per account; it only opens
  with that account's passphrase), as on the phone (mobile/lib/agora/README.md). The member can remove it with
  "Remove from this browser", which shows a warning about backups. Deleting the account now removes it.
  "Register this browser's key" over a different registered key needs the same acknowledgement tick as creating one.

## Remaining limits (be honest)
- **Script served by our own server can still steal keys.** CSP stops injected script, but the server sends the app's
  JavaScript. A compromised server or build, or a malicious insider, can ship code that uses the device key, reads the
  passphrase as it is typed, or calls the unlocked non-extractable key to decrypt. Non-extractable keys stop the raw key
  from being copied out and used offline. They do not stop it being used while the bad code runs. The fix is P2-2:
  signed or installable app builds, Subresource Integrity checked against a published manifest, and reproducible
  builds that third parties can verify.
- Code that is already running can add scripts (that is what `'strict-dynamic'` allows), so one compromised
  first-party chunk or dependency defeats the CSP. See docs/security/SUPPLY_CHAIN.md.
- The device-key layer protects copies of the browser profile and the stored records, not a live XSS. The vault
  passphrase KDF is still PBKDF2. Argon2id is the B9/B10 audit item.
- `style-src-attr 'unsafe-inline'` allows CSS injection in attributes (data leaks through CSS selectors need
  `style` *elements*, which stay nonce-only).
- Prefetch requests (`next-router-prefetch`) skip the proxy, as Next recommends. They return RSC data, not HTML.
- The CSP was not checked under `next dev` or behind Caddy in this lane.

## How to verify
1. `cd web && NEXT_PUBLIC_API_MOCK=1 npm run build && NEXT_PUBLIC_API_MOCK=1 NEXT_PUBLIC_DEV_AUTH=1 npx next start -p 3000`
2. `curl -sI http://localhost:3000/signin`: expect `content-security-policy` with a `'nonce-…'` that changes on every
   request, plus the headers above. `curl -s http://localhost:3000/signin | grep -o 'nonce="[^"]*"' | sort | uniq -c`:
   every `<script>` (including `#agora-config`) carries that request's nonce.
3. In the browser DevTools console on any page, inject markup, for example
   `document.body.insertAdjacentHTML('beforeend','<img src=x onerror="alert(1)">')`. Expect a CSP violation
   ("Executing inline event handler violates…") and no alert. `setTimeout("alert(1)")` must also be blocked
   ('unsafe-eval'). The console should show no CSP violations during normal use.
4. Application tab → IndexedDB → `agora-keys`: `device-key/v1` (a CryptoKey, `extractable: false`) and
   `secret/vault/identity/<user>` (`{v, iv, ct}`). Local Storage must hold no `agora.vault.identity.*` key.
   `agora-securemsg` (after setting up Secure messages) must show ciphertext only: no names, titles, text or keys.
5. Unit tests: `npm test` (`src/lib/security`, `src/lib/keystore`, `src/lib/vault/__tests__/storage.test.ts`,
   `src/lib/securemsg/__tests__`, `src/components/__tests__/group-ai-policy.test.tsx`).

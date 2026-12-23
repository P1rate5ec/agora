# waitlist

The public waitlist behind the signed-out landing page (`/` on the web). It collects the minimum: an e-mail
address, a field of research from a fixed list (or "another field" with at most 60 characters of free text), and
express consent to the exact, versioned wording shown next to the box. Double opt-in: nothing is on the list until
the person opens the single confirmation link.

**Closed by default.** `AGORA_WAITLIST_OPEN=true` accepts sign-ups. Closed, `POST /join` answers
`403 {"detail": "The waitlist is not open yet."}` and the page says so; confirm and unsubscribe always work.

## Settings (`config.py`, `AGORA_WAITLIST_*`)

| Variable | Meaning |
|---|---|
| `AGORA_WAITLIST_OPEN` | `true` opens sign-ups (default off) |
| `AGORA_WAITLIST_SENDER_NAME` | legal name of the sender (CASL identification). Owner-only blank |
| `AGORA_WAITLIST_SENDER_ADDRESS` | postal address of the sender (CASL). Owner-only blank |
| `AGORA_WAITLIST_SENDER_CONTACT` | e-mail or web address for questions; empty = `{AGORA_WEB_URL}/contact` |
| `AGORA_WAITLIST_EMAIL` | `fake` (default, records only) or `smtp` (with `AGORA_SMTP_HOST/_PORT/_USER/_PASSWORD/_FROM`; port 465 = implicit TLS, any other port = STARTTLS, required) |
| `AGORA_WAITLIST_PRIVACY_REVIEWED` | `1` once a lawyer has reviewed the waitlist section of the Privacy policy (production gate) |
| `AGORA_WAITLIST_PENDING_DAYS` | days an unconfirmed address and its link live (default 14) |
| `AGORA_WAITLIST_CLAIM_STALE_MINUTES` | a send claim older than this with no outcome belongs to a stopped worker (default 15, min 5) |
| `AGORA_WAITLIST_JOIN_PER_MINUTE` | joins per minute per network prefix (default 5) |
| `AGORA_WAITLIST_JOIN_PER_MINUTE_PER_ADDRESS` | joins per minute for one address (default 2) |
| `AGORA_WAITLIST_INVITE_DAYS` | days an invite can be used (default 14) |
| `AGORA_WAITLIST_INVITE_TRIES_PER_MINUTE` | invite codes one account may try per minute (default 6) |
| `AGORA_WAITLIST_INVITE_TRIES_PER_MINUTE_NET` | the same per network prefix (default 40) |

**Production rule.** With `AGORA_ENV=production` the waitlist only opens when all of these hold (`config.problems()`):
a plausible legal sender name (3+ letters) and postal address (20+ characters with a civic number, box or postal
code); `AGORA_WAITLIST_EMAIL=smtp` with `AGORA_SMTP_HOST` the DNS name of a real relay (not localhost, an IP
address, a dotless name or a reserved test name such as `.invalid`, `.test`, `.local`, `example.*`); a numeric
`AGORA_SMTP_PORT`; an explicit `AGORA_SMTP_FROM` on a real domain (compose's fallback `no-reply@localhost` is refused);
an https `AGORA_WEB_URL`; and `AGORA_WAITLIST_PRIVACY_REVIEWED=1`. Otherwise it stays closed exactly as if the switch
were off, and `GET /admin/summary` lists what is missing (setting names only, never values). The e-mail part
(`config.mail_problems()`) also holds the confirmation job: a worker whose own settings are incomplete sends nothing
and leaves the sign-ups untouched. Mail always goes over TLS with a verified certificate (implicit TLS on 465,
STARTTLS elsewhere; a relay without STARTTLS gets nothing), in every environment. This is enforced at request time
because module settings cannot join the core start-up check (`core/config.problems`) without a core change.

## CASL and privacy

- **Consent record**: each row keeps `consent_version` (a key of `wording.CONSENT`, append-only: old versions are
  never edited or removed), the language shown, `consent_sender` (name and address at that moment) and
  `consented_at`; `confirmed_at` records the double opt-in. The web page shows the wording it gets from
  `GET /status`, so what is recorded is what was displayed; a stale page gets `409` and must reload.
- **Identification**: the consent box and every e-mail name the sender (legal name, postal address, contact) and say
  how to unsubscribe.
- **One confirmation, never more** (`jobs.py` has the state diagram): `join` never sends anything. The job
  `waitlist.send_confirmations` (every minute) claims a pending row (`status=claimed`, token hash and
  `confirmation_sent_at` set, committed) before it contacts the relay. Right before the SMTP DATA command (after the
  relay accepted sender and recipient) it moves the row to `handed_off` with a compare-and-set on its own token hash
  and commits; only the worker holding that claim can pass this point, and only once.
  - Relay failure before the hand-off (connection, TLS, login, sender refused, any 4xx): nothing was sent. The claim
    is released (row back to `pending`, no token), the batch stops, and the job waits 1, 2, 4 ... 60 minutes before
    trying again (counter `send_backoff`; reset by a success). An outage never deletes a sign-up.
  - Permanent refusal (5xx for the recipient or the message): deleted, counted `send_refused`.
  - Failure while or after the content was transmitted (connection lost, timeout): the relay may have it, so it is
    never sent again. The row is deleted (counted `send_failed`) rather than kept as "sent", so the person can join
    again at once instead of every re-join being a silent no-op until the window ends.
  - A worker that stopped mid-send: a `claimed` row older than `CLAIM_STALE_MINUTES` provably sent nothing and is
    re-queued; a stale `handed_off` row may have been sent and is deleted (`send_failed`). A worker that wakes after
    its claim was re-queued fails the compare-and-set and sends nothing.
  - **The one way an address can get two confirmation messages**: its first message possibly went out (a
    `send_failed` case above, e.g. the connection dropped after DATA, or a worker paused for longer than
    `CLAIM_STALE_MINUTES` between its hand-off commit and DATA) and the person then joins AGAIN: the second message
    answers their second request. The system never sends a second message for one request. This relies on the
    claim and hand-off commits being real commits, which they are inside the worker (`agora.jobs.commit_point`);
    called outside a worker the job only flushes and a crash could roll a claim back.
  Joining again while pending, confirmed or mid-send changes nothing and sends nothing. After `PENDING_DAYS` an
  unconfirmed row and its address are deleted (`waitlist.purge_expired`, hourly; counted `expired`); only a NEW
  request after that can produce a new confirmation.
- **Unsubscribe works at once and without signing in**: the link in every e-mail opens the web page
  `/waitlist/unsubscribe#token=...` (one button), and the `List-Unsubscribe` / `List-Unsubscribe-Post` headers
  (RFC 8058) let mail clients unsubscribe in one click (`POST /unsubscribe/one-click?token=`). The row is deleted
  in the same request; only the anonymous counter `unsubscribed` goes up. The confirmation e-mail carries the same
  link ("this was not me").
- **No enumeration**: `join` gives the same status and body for a new, pending or confirmed address and runs the
  same statements for each (drop an expired unconfirmed row, `INSERT ... ON CONFLICT DO NOTHING`, one counter
  update so every join commits a write), and never sends mail on the request path. Measured in process on SQLite
  (1500 pairs): before, new 940 us vs known 614 us median (1.53x); after, 1460 us vs 1449 us (1.01x).
- **Tokens**: the confirm token is 32 random bytes; only its SHA-256 is stored. The unsubscribe token is
  `<row id>.<HMAC>` keyed with `AGORA_SECRETS_KEY` (else the webhook secret): nothing is stored, it never expires
  while the row exists (CASL: at least 60 days). Rotating that key breaks old unsubscribe links. A malformed or
  non-ASCII token is a plain `400` (shape checked first, then a constant-time comparison of bytes). Tokens travel in
  the web page's `#fragment` and then in a POST body, never in a URL that the API or web server logs.
- **No IP address and no address in logs**: rate limits use the shared limiter (`core.ratelimit`: Redis when the
  app's limiter uses Redis, else in process) with HMAC keys of the caller's network prefix and of the address.
  Neither is stored in the table. Log lines never contain an address or a token.
- **Addresses** are normalised (NFC, trimmed, lower-cased, IDNA domain) and validated without DNS lookups; quoted
  local parts, IP literals and non-ASCII local parts are refused.
- No age question and no age statement: the Terms and Privacy pages carry the age rule.

## Invites (`invites.py`, `invite_jobs.py`, `invite_routes.py`)

An invite lets one person become a member while Agora is invite-only. The account module asks for it at the one-time
sign-up check (`account/admission.py`); this module makes, sends and uses up the codes.

- **Code**: `AGORA-XXXXX-XXXXX-XXXXX-XXXXX`, 100 random bits, no look-alike letters. Only its SHA-256 is stored. In links it
  travels in the `#fragment` of `/invite`, which browsers never send to a server.
- **Table** `waitlist_invites`: at most one row per waitlist address (two admins together invite nobody twice).
- **Status** for staff: waiting, invited, joined, expired, revoked, refused (the relay said no for good), unsure (the relay
  may have it; never sent twice by itself, staff may send again).
- **Who is e-mailed**: only confirmed waitlist rows, oldest confirmation first. Unsubscribing deletes the row, also between
  the button and the sending, so nobody who unsubscribed can be written to (a code they already received still works until
  it expires). Anyone else: staff make a link, shown once; no address is
  stored and nothing is sent.
- **Sending**: `waitlist.send_invites` (every minute) with the claim, hand-off and back-off of the confirmation job. The code is
  made at that moment. It sends nothing while the sender or relay settings are incomplete or Agora is paused or full.
  English or French, with sender name, postal address, contact and the working unsubscribe link and headers.
- **Not bound to the invited address**, on purpose: people sign in with ORCID, a relay or an institution's address, and a
  bound code would have to tell a stranger that it is real. A forwarded code still admits one person.
- **No oracle**: wrong, used, withdrawn and expired codes get one answer; tries are limited per account and per network.
- **One use**: a single conditional UPDATE, in the same transaction as the admission. A refused birth date, a pause or a full
  Agora leaves the invite unused.
- **Erasure**: when a member deletes their account the invite's link to them goes too (`handlers.py`). Their export has
  when they were invited and joined.

## Operations: the one-click unsubscribe URL

RFC 8058 needs the token in the URL itself: `POST /v1/waitlist/unsubscribe/one-click?token=<row id>.<HMAC>`. Whoever
holds that URL can delete the address, and the row id is in it, so **no access log may record the query string of
this path**. As shipped: uvicorn runs with `--no-access-log` and the app's own request log drops query strings
(`core/http.py`); Caddy's access log (`infra/caddy/Caddyfile`, snippet `access_log`, and the global `log default`)
filters `request>uri` with a regexp that replaces everything from `?` on, and UUID-like ids, with `:id`, and deletes
all request headers. Keep it that way: any new proxy, load balancer, CDN or WAF in front of the API must also drop
the query string (or not log) for `/v1/waitlist/unsubscribe/one-click`.

## Erasure (people who are not members)

1. Any waitlist e-mail has the unsubscribe link: it deletes the address immediately.
2. An unconfirmed address deletes itself after `PENDING_DAYS` days.
3. Lost the e-mail? Write to the sender contact shown on the page and in every e-mail
   (`AGORA_WAITLIST_SENDER_CONTACT`, default the Contact page). A human admin runs `POST /admin/erase`
   (reason required, recorded in the staff audit log); the answer says whether anything was removed.
   Confirm the request comes from the address's owner (reply from that address) before erasing.

Retention of confirmed addresses after launch is an owner decision (docs/NEEDS_HUMAN.md).

## Routes (`/v1/waitlist`)
- `GET /status` (public): `{open, consent: {version, text: {en, fr}}, sender: {name, address, contact}, fields:
  [{key, label: {en, fr}}], field_other_max, pending_days}`.
- `POST /join` (public) `{email, field, field_other?, consent: true, consent_version, lang: en|fr}` -> `202
  {"status": "check_inbox"}`. `403` closed, `409` stale consent version, `422` invalid, `429` rate limited.
- `POST /confirm` (public) `{token}` -> `{"status": "confirmed"}` (idempotent); `400` invalid or expired.
- `POST /unsubscribe` (public) `{token}` -> `{"status": "removed"}` (also when already gone); `400` bad link.
- `POST /unsubscribe/one-click?token=` (public, RFC 8058; body ignored) -> same.
- Staff, human admins only (`require_admin`, agents refused): `GET /admin/summary` (counts only: confirmed by field,
  pending, join requests, removal counters, open state, problems, and `sending`: `deferred_total`,
  `consecutive_deferrals`, `maybe_sent_deleted`, `refused_deleted`, `in_flight`, `last_failure_at`,
  `next_attempt_at`; no address, no relay reply; audited `waitlist.summary`), `POST /admin/export {reason}` (confirmed rows with their consent
  record and a working unsubscribe URL; audited `waitlist.export`), `POST /admin/erase {email, reason}` (audited
  `waitlist.erase`).

- `POST /invites/check` (public) `{code}` -> `{status: ready|invalid|paused|full}`; uses nothing up; `429` over the limit.
- Staff, human admins only, audited: `GET /admin/invites?status=&limit=&offset=` (counts, places left, who is waiting per
  field, why nothing goes out, shortened addresses), `POST /admin/invites/preview {field?, count}`,
  `/admin/invites/batch {field?, count, reason}`, `/admin/invites/one {email, reason}` (404: not a confirmed address),
  `/admin/invites/link {reason}` (the only answer that ever contains a code), `/admin/invites/{id}/resend`, `/admin/invites/{id}/revoke`.

## api.py
- `summary(db) -> dict` (the staff counts; no address).
- `invite_usable(db, code) -> bool`, `use_invite(db, code, user_id) -> bool` (atomic, once), `allow_invite_try(app_state, ip, user_id) -> bool`.
- `export_user_data(db, user_id)`.
- `PERIODIC_JOBS`: `waitlist.send_confirmations` (60 s), `waitlist.send_invites` (60 s), `waitlist.purge_expired` (3600 s).

## Events
Consumes `user.deleted`; publishes none. Calls `staffaudit.api.record` from the staff routes.

## Not done / needs a human
- Sender legal name, postal address and contact, the SMTP relay, and the lawyer's review of the waitlist section of
  the Privacy policy (web `src/content/legal/privacy.ts`, section "The waitlist"), then
  `AGORA_WAITLIST_PRIVACY_REVIEWED=1` (docs/NEEDS_HUMAN.md).
- Invites are the only mail to confirmed addresses. For any other mailing use the export: it carries each address's
  unsubscribe URL.

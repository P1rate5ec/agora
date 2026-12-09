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
| `AGORA_WAITLIST_EMAIL` | `fake` (default, records only) or `smtp` (with `AGORA_SMTP_HOST/_PORT/_USER/_PASSWORD/_FROM`) |
| `AGORA_WAITLIST_PENDING_DAYS` | days an unconfirmed address and its link live (default 14) |
| `AGORA_WAITLIST_JOIN_PER_MINUTE` | joins per minute per network prefix (default 5) |
| `AGORA_WAITLIST_JOIN_PER_MINUTE_PER_ADDRESS` | joins per minute for one address (default 2) |

**Production rule.** With `AGORA_ENV=production` the waitlist only opens when the sender name, the postal address,
a real e-mail sender (`smtp` + `AGORA_SMTP_HOST`) and an https `AGORA_WEB_URL` are set; otherwise it stays closed
exactly as if the switch were off, and `GET /admin/summary` lists what is missing (setting names only). This is
enforced at request time because module settings cannot join the core start-up check (`core/config.problems`)
without a core change.

## CASL and privacy

- **Consent record**: each row keeps `consent_version` (a key of `wording.CONSENT`, append-only: old versions are
  never edited or removed), the language shown, `consent_sender` (name and address at that moment) and
  `consented_at`; `confirmed_at` records the double opt-in. The web page shows the wording it gets from
  `GET /status`, so what is recorded is what was displayed; a stale page gets `409` and must reload.
- **Identification**: the consent box and every e-mail name the sender (legal name, postal address, contact) and say
  how to unsubscribe.
- **One confirmation, never more**: `join` never sends anything. The job `waitlist.send_confirmations` (every minute)
  claims each new pending row (sets `confirmation_sent_at`, committed) before it sends, so a crash or a second
  worker cannot send twice. A failed send deletes the sign-up (counted `send_failed`) rather than retrying; the
  person may join again. Joining again while pending or confirmed changes nothing and sends nothing. After
  `PENDING_DAYS` an unconfirmed row and its address are deleted (`waitlist.purge_expired`, hourly; counted
  `expired`); only a NEW request after that can produce a new confirmation.
- **Unsubscribe works at once and without signing in**: the link in every e-mail opens the web page
  `/waitlist/unsubscribe#token=...` (one button), and the `List-Unsubscribe` / `List-Unsubscribe-Post` headers
  (RFC 8058) let mail clients unsubscribe in one click (`POST /unsubscribe/one-click?token=`). The row is deleted
  in the same request; only the anonymous counter `unsubscribed` goes up. The confirmation e-mail carries the same
  link ("this was not me").
- **No enumeration**: `join` gives the same status and body for a new, pending or confirmed address, does the same
  database work up to one insert, and never sends mail on the request path.
- **Tokens**: the confirm token is 32 random bytes; only its SHA-256 is stored. The unsubscribe token is
  `<row id>.<HMAC>` keyed with `AGORA_SECRETS_KEY` (else the webhook secret): nothing is stored, it never expires
  while the row exists (CASL: at least 60 days). Rotating that key breaks old unsubscribe links. Tokens travel in
  the web page's `#fragment` and then in a POST body, never in a URL that the API or web server logs (the one-click
  URL has a query string, and the access log records paths only).
- **No IP address and no address in logs**: rate limits use the shared limiter (`core.ratelimit`: Redis when the
  app's limiter uses Redis, else in process) with HMAC keys of the caller's network prefix and of the address.
  Neither is stored in the table. Log lines never contain an address or a token.
- **Addresses** are normalised (NFC, trimmed, lower-cased, IDNA domain) and validated without DNS lookups; quoted
  local parts, IP literals and non-ASCII local parts are refused.
- No age question and no age statement: the Terms and Privacy pages carry the age rule.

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
  pending, removal counters, open state, problems), `POST /admin/export {reason}` (confirmed rows with their consent
  record and a working unsubscribe URL; audited `waitlist.export`), `POST /admin/erase {email, reason}` (audited
  `waitlist.erase`).

## api.py
- `summary(db) -> dict` (the staff counts; no address).
- `PERIODIC_JOBS`: `waitlist.send_confirmations` (60 s), `waitlist.purge_expired` (3600 s).

## Events
None published or consumed. Calls `staffaudit.api.record` from the staff routes.

## Not done / needs a human
- Sender legal name, postal address and contact, the SMTP relay, and a Privacy-policy section about the waitlist
  (docs/NEEDS_HUMAN.md).
- No mailing to confirmed addresses is built here (launch invitations are a later, separate decision); the export
  carries each address's unsubscribe URL so any such mailing keeps a working link.

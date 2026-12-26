# support

Help desk: members (and, for sign-in trouble only, signed-out visitors) open tickets; staff answer from a queue.
Free-speech policy: no content filter on tickets, only length limits (subject 3-200, body 10-5000 characters) and a
daily cap.

Categories: `account`, `security`, `safety`, `billing`, `bug`, `feature`, `privacy`, `other`. A `privacy` ticket
needs `privacy_kind` (`access`, `correct`, `delete`, `withdraw_consent`; PIPEDA requests) and gets `due_by` =
created + 30 days; the staff queue lists those first. Statuses: `open` (waiting on staff), `waiting` (waiting on the
member), `closed`. A member reply reopens a closed ticket.

Feedback: `POST /feedback {rating: 1..5, text?}` (member) is the optional "How is Agora working for you?" form in Settings >
Help. It opens a ticket with the category `feedback` (only this form makes one), so staff answer it in the same queue
(`GET /queue?category=feedback`). It carries the member's id like any ticket, is in their export and is deleted with the
account. At most 2 in 24 hours, apart from the cap on other tickets.

## Routes (`/v1/support`)
- `GET /categories` (public)
- Member (`MemberHuman`: human, passed the age check): `POST /tickets {category, subject, body, privacy_kind?}`
  (201; 429 after `AGORA_SUPPORT_DAILY_CAP`, default 5, per 24 h), `GET /tickets` (`{items}`), `GET /tickets/{id}` (with
  messages; staff author ids hidden), `POST /tickets/{id}/reply {body}`, `POST /tickets/{id}/close`.
- Signed out (no auth): `POST /contact {email, subject, body, category="account"}`. Only `account` (locked out,
  can't sign in); any other category is 401. Capped at `AGORA_SUPPORT_SIGNED_OUT_DAILY_CAP` (default 3) per 24 h
  per sender key and per email. The sender key is an HMAC (server secret) of the IP's /24 or /48 prefix; the raw
  IP is never stored.
- Staff (`require_moderator`): `GET /queue?status=open&category=` (`{items}`), `GET /queue/{id}`,
  `POST /queue/{id}/reply {body, status="waiting"}` (notifies the member, kind `support.reply`; for a signed-out
  ticket sends an email through `mailer.py`), `POST /queue/{id}/status {status}`,
  `POST /queue/{id}/messages/{message_id}/resend` (try a failed reply e-mail again; 409 when it has not failed, 503 when
  this server cannot send mail).
  Staff answers carry `email_delivery` per e-mailed reply and per ticket (the worst one): `sending`, `retrying`, `failed`,
  `sent` (the mail server took it), or null when nothing goes out by e-mail. A ticket with a failed reply is listed in the
  `open` queue whatever its status, so it is not lost behind "waiting".

- Error counts from the apps (`crashes.py`): see "Errors reported by the apps" below. At most 200 different rows a day
  (the rest count as `/[...]`); job `support.purge_crash_counts` deletes them after 30 days.

## api.py
- `export_user_data(db, user_id)` (used by the account data export), `open_ticket_count(db, user_id)`,
  `open_work(db, since, now)` (counts only, for `staffaudit/alerts.py`), `waiting(db)` (what waits, with the oldest time) and
  `crashes_in_days(db, days)` (both for the staff Launch page).

## Events
- Publishes `notify` (via `core.notify`) on staff reply. Consumes `user.deleted` (erases the member's tickets).

## Not done
- Replies to signed-out tickets are e-mailed after commit by the side effect `support.email_reply` (`delivery.py`,
  ids only in its payload, retried, stable Message-ID). `mailer.py` (on the shared `agora/smtp.py`): `SmtpMailer` when `AGORA_SMTP_HOST` is set (TLS
  only: STARTTLS, or implicit TLS on port 465), a recording fake in dev and tests; production without SMTP answers
  503 to such a reply instead of pretending to send. Never run against a real mail server.
- Job `support.purge_signed_out` (daily): closed signed-out tickets, with the visitor's address and messages, are
  deleted `AGORA_SUPPORT_SIGNED_OUT_RETENTION_DAYS` (default 180) days after closing. The period needs legal sign-off.

## Errors reported by the apps

`POST /v1/support/crash` (anonymous, rate limited per network): `route` (screen pattern, never an address), `digest`
(a code), optional `platform` (`web` | `ios` | `android`, default web) and `release`. No message or stack text is
accepted. `GET /v1/support/crashes` (staff) groups them by app and release. Kept 30 days. The web app reports error
pages and uncaught errors; the phone app reports Flutter and uncaught errors in release builds. Members switch it off
in Settings, Privacy (web: this browser, also off for Do Not Track / Global Privacy Control).

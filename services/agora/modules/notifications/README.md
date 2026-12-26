# notifications

One inbox and one push relay for Agora. Stores in-app notifications, honours per-user preferences, sends push via APNs/FCM.

## The table of kinds (`data/kinds.json`, `kinds.py`)
Every kind the backend sends is declared there once: its category, icon, the switch a member turns it off with, the pages of
the web app it opens (`to`: the first whose `{ids}` are all in `data`), `private` (outside the app only a neutral line) and
`locked` (channels that stay on). A row inherits from its module's row. **A new `notify(...)` kind needs a row**, then
`python3 scripts/notification_kinds.py` (repository root) writes the web app's copy; `tests/notifications/test_kind_table.py`
fails when source and table differ in either direction, when a page does not exist, or when the copy is old.
Pass the kind as a plain string (or through a helper the scan can follow, `tests/notifications/kindscan.py`).
The API answers each item with `link`: the page it opens for this member now, or null. The sender's own `data.link` wins;
a page of a feature that is off for the member is never named, so an old item cannot open a dead page.

## Flow
`agora.core.notify.notify(...)` publishes `notify` -> `handlers.on_notify` -> `service.deliver`: stores a `notifications_items` row
(if `in_app` on for the kind) and queues a `notifications_outbox` row (if `push` on; deferred to the end of the user's quiet hours).
`process_outbox(db)` (job, every minute) sends due rows, and due e-mails. Each push/e-mail row is claimed before sending (`claim.py`: conditional UPDATE to `sending` with a 5-minute lease, `FOR UPDATE SKIP LOCKED` on Postgres, owner-checked finish, commit per row inside the worker), so parallel workers and the test send never send one row twice; a crashed sender's row is recovered after the lease, and every delivery carries the row id as idempotency key (APNs `apns-collapse-id`, FCM `collapse_key`/tag, Web Push `Topic`, stable e-mail `Message-ID`). `(user_id, ref)` is unique on `notifications_items` (concurrent duplicates become no-ops).
An account that is paused or has not passed the age check (status `pending`, or `age_passed` false; an agent goes with its owner: `mail.paused_recipient`) gets only `security.*` notices, plus `moderation.*` notices and `support.*` replies kept in-app (never pushed or e-mailed while paused, so they are there after a release or the age check): other kinds are not stored, and pushes or e-mails queued before the pause are marked `skipped` when their turn comes.
Send-time check (`sendcheck.py`): when a queued push or e-mail comes up it is read again against the release registry
and the one contact rule. Its module switched off since, the recipient banned, deactivated or deleted since, or the
member who caused it (`actor_id`, kept in the push row and never sent to a push service) no longer reachable or in a
block with the recipient, or (`matching.new_fit`) the member turned that notice off: the row is marked `dropped` (never sent, never retried). `security.*` notices are exempt.
Quiet by design:
- **One place, one line** (`batching.py`): messages of a conversation and likes, reposts and quotes of a post are counted on
  the unread item that is there ("4 new messages from Ada"); a conversation pushes again after 3 minutes at most.
- **Many at once** (`outbox.py`): more than 6 waiting pushes for a member become one ("12 new notifications"), then 15 calm
  minutes. A push whose item was read meanwhile, or that is about something that is over, is dropped. Security notices and
  `priority: "high"` always go alone.
- **Blocked**: nothing is stored or sent, in either direction. **Muted**: other kinds are stored but never push or e-mail;
  chat and feed of a muted person are not stored.
- More than 8 security e-mails in an hour: one more says the rest is in the app.
Pause all (`paused_until`) skips push and the e-mail digest while it lasts (in-app items still collect). `security.*` kinds ignore
pause and quiet hours and are also e-mailed at once (when the member has an e-mail address). Transient errors retry with exponential backoff (30s x 2^n, 6 attempts,
only to the devices that still failed); `unregistered` responses delete the device token.

## Routes (`/v1/notifications`, all need auth, scoped to the caller)
- `GET /` merged list `{items, unread_count, next_cursor, next_before}` ordered by (created_at, id) desc; query `unread_only`, `limit`, `cursor` (opaque keyset cursor = `next_cursor`), `before` (accepts the same cursor, which `next_before` now carries, or a legacy ISO time). Each item: `{id, kind, title, body, data, source, read, read_at, created_at, actor}`; `actor` is `{user_id, display_name}` only for kinds where naming a human actor is the point (`actors.ACTOR_KEYS`: `connect_request`, `request_accepted`, `group_invite`, `chat.message`; each producer checked), resolved at read time as the recipient may see them (`profile.api.visible_names`, one batch per page). An item about or caused by someone the recipient may no longer see (a block either way, banned, deactivated, deleted, held; `sendcheck.subject_id`) is shown neutral: generic title, empty body, `actor: null` and no value naming that member in `data`; the same for every reason; every other kind (Questions, votes, feed likes/reposts, anonymous activity) is always `actor: null`
- `GET /unread-count`, `POST /{id}/read`, `POST /read-all`
- `GET|PUT /preferences`: `{kinds: {"<kind or prefix or *>": {in_app, push, email, email_digest}}, language: en|fr, quiet_start "HH:MM", quiet_end, timezone, push_include_body, clear_quiet}`.
  Most specific kind wins (`chat.message` > `chat` > `*`). Defaults: in_app on, push on, email_digest off, email = `AGORA_NOTIFY_EMAIL_DEFAULT`.
  Channels are merged one by one, so a client that does not know a channel never clears it. `email_kinds` lists the kinds
  that have the `email` channel.
  Also returns `paused_until` (ISO or null), `paused_indefinitely`, `email_include_body`, `email_opt_out` (PUT accepts the last two).
- `POST /pause {duration: 1h|8h|24h|forever|off}`, `DELETE /pause` (resume); answer = preferences.
- `GET /controls` preferences + `email {address, digest_kinds, digest_on, opted_out}` + `webpush {configured, subscriptions}`.
- `GET /mail-health` (admin): `{relay: smtp|none|fake, ok, retrying, oldest_retrying_at, failed_7d, sender_identity, suppressed, last_error, last_error_at}`; no address or text.
- `POST /mail-retry`: the member's address works again (`email.problem` in `/controls` is `bounce` or `complaint`); 3 a day.
- `POST /mail-events` (no sign-in; secret `AGORA_MAIL_EVENTS_SECRET`): bounces and complaints from the mail provider, see docs/RUNBOOK.md.
- `POST /test` the member's own test notification, pushed at once (ignores pause/quiet) -> `{devices, sent}`.
- `GET /webpush/public-key` (no auth) -> `{public_key, configured}`; `POST /webpush/subscriptions {endpoint, keys: {p256dh, auth}}`
  (browser PushSubscription.toJSON(); endpoint must be https on a known push service: FCM, Mozilla, Windows, Apple, plus
  `AGORA_WEBPUSH_ALLOWED_HOSTS`); `DELETE /webpush/subscriptions?endpoint=`. Stored in the devices table, platform "web".
- `POST /unsubscribe?token=` (no auth; signed token, no expiry, CASL/RFC 8058 one-click): sets `email_opt_out` (no digests and no notice e-mail;
  security notices still go out). `GET` shows a page with one button and changes nothing: mail scanners open every link.
- `POST /devices {platform: ios|android|web, token, app_version}`, `DELETE /devices?token=` (tokens unique; re-registering moves it; web
  tokens are validated as subscriptions like above)
- `POST /relay/zulip` Zulip push bouncer shape (see below)

## api.py
For the anonymous staff Launch figures only (`staffaudit/README.md`): `reading_times(db)` and `mail_health(db)`: member ids, counts and times, never content.

`listening(db, user_ids, kind, now=None) -> set[str]` (who would get this kind now: not paused, a channel on),
`language_of(db, user_id) -> "en" | "fr" | None`,
`unread_count(db, user_id) -> int`, `export_user_data(db, user_id) -> dict`, `process_outbox(db) -> dict` (stats; push + e-mail),
`send_digests(db, now=None) -> dict`, `delete_items(db, user_id, kind, data_match=None) -> int` (undo of test-only seeding;
also drops their queued pushes). Jobs: `notifications.process_outbox` (registry, every minute) and
`notifications.email_digest` (`PERIODIC_JOBS` in api.py, hourly; one digest per member per day or week).

## E-mail (`emailer.py`, `mail.py`)
`EmailSender` client: `SmtpEmailSender` on the shared `agora/smtp.py` (implicit TLS on port 465, STARTTLS on any other, never
plain text) when `AGORA_SMTP_HOST` is set. Without it: `FakeEmailSender` (records) in dev and tests; in production nothing
counts as sent, rows stay queued and are retried for three days, and `mail-health` says so. Env: `AGORA_SMTP_HOST`, `AGORA_SMTP_PORT` (587), `AGORA_SMTP_USER`, `AGORA_SMTP_PASSWORD`,
`AGORA_SMTP_FROM`. Queue table `notifications_email_outbox` (address looked up at send time, never stored); retries 60s x 2^n,
6 attempts. Agora footer (with `AGORA_MAIL_SENDER_NAME`/`_ADDRESS` when set), unsubscribe link in the body and
`List-Unsubscribe`/`List-Unsubscribe-Post` headers. The HTML version is made from the plain text when it is sent
(`agora/mailhtml.py`, also for support and waitlist mail): light and dark, no images, only links to Agora itself.
Digest (`digest.py`, daily or weekly by `digest_every`): unread, non-security items since the last digest whose kind has
`email_digest` on, grouped by category, the same words once with a count, at most 30 lines, each with the address it opens;
titles only unless `email_include_body`. Nothing about someone the member blocked, muted or may no longer see; none when
nothing is left; held during quiet hours and pause.
Suppressed addresses (`suppression.py`): after a bounce nothing is sent, after a complaint only security notices.

### Notice e-mail (`notices.py`)
For `connect_request`, `request_accepted`, `group_invite`, `group_join_approved`, `group_interview`,
`group_interview_decision` and `matching.new_fit` (a number of people, never a name) only, when the kind's `email` channel is on (default: `AGORA_NOTIFY_EMAIL_DEFAULT`, off).
`notifications_email_notices` holds ids; the text is written at send time from what the recipient may see then: who (or
"Someone") and what kind, never message text, a note or a private group's name. A notice waits 10 minutes, then one mail
carries everything waiting; the next is at least 3 hours later. Dropped when read or already seen in the list, answered,
older than 3 days, blocked or no longer reachable; held during quiet hours and pause. English or French by `language`, both
when never chosen. Unsubscribe link and headers as for digests. A declined join request creates no notification, so no mail.

## Events
Consumes: `notify`; `chat.message` {message_id, user_id (sender), recipient_user_ids, text, ...} -> kind `chat.message`, de-duplicated by
message_id, skips the sender and blocked pairs (`moderation.api.is_blocked`, lazy); `feed.notification` {user_id, type, id, from_user_id?, status_id?, url?}
-> kind `feed.<type>` for follow, follow_request, mention, favourite, reblog, status, poll, update, quote (`feed.other` for any other type; review L5) with a fixed neutral title, an empty body and `data` {status_id, url, id} (payload `title`/`text`
are ignored, audit N12) (produced by the bridge's `poll_feed_notifications` job for follows and mentions; verified live
on Mastodon 4.7.3 by `tests/live/test_engine_events_live.py`); `user.deleted` -> purges all rows. Publishes nothing.

## Push providers (`providers.py`)
Fake (default; records messages), `APNsProvider` (ES256 JWT, HTTP/2, injectable transport; JWT tested with a generated key),
`FCMProvider` (HTTP v1, service-account RS256 assertion -> OAuth token, cached), `WebPushProvider` (`webpush.py`: VAPID ES256 JWT,
RFC 8291 aes128gcm encryption with `cryptography`, tested by decrypting as a browser would; payload `{title, body, kind, item_id}`,
body generic unless `push_include_body`). Web push env: `AGORA_WEBPUSH_VAPID_PRIVATE_KEY` (base64url scalar or PEM),
`AGORA_WEBPUSH_VAPID_PUBLIC_KEY` (optional, derived), `AGORA_WEBPUSH_SUBJECT`; unset = fake.
Config (env): `AGORA_APNS_KEY_PATH`, `AGORA_APNS_KEY_ID`, `AGORA_APNS_TEAM_ID`, `AGORA_APNS_TOPIC`, `AGORA_APNS_SANDBOX=1`,
`AGORA_FCM_SERVICE_ACCOUNT` (path to JSON), `AGORA_ZULIP_RELAY_SECRET`. The real HTTP/2 transport needs `pip install httpx[http2]` (not installed here).
Privacy: push carries title + `kind` + `item_id` only; body only if the user sets `push_include_body`.

## Zulip push bouncer compatibility (partly UNVERIFIED)
A self-hosted Zulip server with a push bouncer configured POSTs to the bouncer's `/api/v1/remotes/push/notify` with HTTP basic auth
(server uuid : api key) and a JSON body listing device tokens plus `apns_payload` / `gcm_payload`. `POST /relay/zulip` implements that
from memory of Zulip's docs: auth by `Authorization: Basic uuid:secret` or `X-Agora-Relay-Secret` equal to `AGORA_ZULIP_RELAY_SECRET`
(503 if unset), fields `apple_devices`, `android_devices`, `apns_payload`, `gcm_payload`; response lists `deleted_devices`.
NOT confirmed against a running Zulip: exact field names, the server registration endpoints (`/remotes/server/register`),
the token registration (`/remotes/push/register`), newer E2EE push device registration (Zulip 11+), and the Flutter app's expectations.
Also the forked app must register its tokens with Zulip so Zulip knows them. Needs real Apple/Google keys (docs/NEEDS_HUMAN.md).

## Stubbed
Real network transports untested (SMTP server, browser push services).

## Lock-screen privacy (third-pass audit N12, `pushprivacy.py`)
- Push title is generic by default ("New message on Agora", "New activity on Agora", "New notification on Agora"); no
  body. The member's `push_include_body` setting ("Show previews") sends the real title and body. The member's own test
  notification keeps its fixed title.
- Chat and feed notifications store no message or post text (reference only: `ref`, `status_id`/`url`). Job
  `notifications.prune_items` (daily): deletes items older than 180 days and clears the body of chat and feed items
  stored before this change (returns `chat_text_cleared` and `feed_text_cleared`; idempotent, keeps title and link).
- Chat-engine relay: the iOS `aps.alert` is replaced by a generic line unless the device's member allows previews
  (Android payloads are app-rendered data; content is already redacted by the engine setting).

Kinds of a switched-off module are not stored, listed, counted, pushed or e-mailed (`hidden.py`). A kind belongs to module `m` when it is `m` or starts with `m.`; kinds named otherwise are found through the table of kinds. `security.*` is never hidden.
- Features whose name alone says something about the member (`private` in the table of kinds: Outside Ear, secure messages, anomalies, handovers, references, moderation, staff alarms):
  their pushes and digest lines are always the generic line, without text and with the kind `agora.update`, whatever the
  preview settings say. The app shows the real item, and the queued row keeps its kind for the checks before sending.

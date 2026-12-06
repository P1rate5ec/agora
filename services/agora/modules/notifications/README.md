# notifications

One inbox and one push relay for Agora. Stores in-app notifications, honours per-user preferences, sends push via APNs/FCM.

## Flow
`agora.core.notify.notify(...)` publishes `notify` -> `handlers.on_notify` -> `service.deliver`: stores a `notifications_items` row
(if `in_app` on for the kind) and queues a `notifications_outbox` row (if `push` on; deferred to the end of the user's quiet hours).
`process_outbox(db)` (job, call every few seconds) sends due rows. Transient errors retry with exponential backoff (30s x 2^n, 6 attempts,
only to the devices that still failed); `unregistered` responses delete the device token.

## Routes (`/v1/notifications`, all need auth, scoped to the caller)
- `GET /` merged list `{items, unread_count, next_before}`; query `unread_only`, `limit`, `before` (ISO time)
- `GET /unread-count`, `POST /{id}/read`, `POST /read-all`
- `GET|PUT /preferences`: `{kinds: {"<kind or prefix or *>": {in_app, push, email_digest}}, quiet_start "HH:MM", quiet_end, timezone, push_include_body, clear_quiet}`.
  Most specific kind wins (`chat.message` > `chat` > `*`). Defaults: in_app on, push on, email_digest off.
- `POST /devices {platform: ios|android|web, token, app_version}`, `DELETE /devices?token=` (tokens unique; re-registering moves it)
- `POST /relay/zulip` Zulip push bouncer shape (see below)

## api.py
`unread_count(db, user_id) -> int`, `export_user_data(db, user_id) -> dict`, `process_outbox(db) -> dict` (stats).

## Events
Consumes: `notify`; `chat.message` {message_id, user_id (sender), recipient_user_ids, text, ...} -> kind `chat.message`, de-duplicated by
message_id, skips the sender and blocked pairs (`moderation.api.is_blocked`, lazy); `feed.notification` {user_id, type, id, from_user_id?, title?, text?}
-> kind `feed.<type>` (produced by the bridge's `poll_feed_notifications` job for follows and mentions; verified live
on Mastodon 4.7.3 by `tests/live/test_engine_events_live.py`); `user.deleted` -> purges all rows. Publishes nothing.

## Push providers (`providers.py`)
Fake (default; records messages), `APNsProvider` (ES256 JWT, HTTP/2, injectable transport; JWT tested with a generated key),
`FCMProvider` (HTTP v1, service-account RS256 assertion -> OAuth token, cached), `WebPushProvider` (placeholder, not implemented).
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
Web Push, email digest sending (flag stored only), real network transports untested.

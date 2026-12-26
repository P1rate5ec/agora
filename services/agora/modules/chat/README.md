# chat

The Chats screen's API (Kimi V1 plan, Phase 2 item 4 and "Chat contract without rebuilding Zulip"): the member's
recent conversations (group channels + DMs) with last-message preview, unread count, membership/provisioning state
and exact deep links into the chat engine's web app. The chat engine stays unmodified; everything goes through the
bridge (`recent_conversations`, `dm_members`; optional methods, used with `getattr`).

## Privacy
- Previews are read from the engine at request time and returned with `Cache-Control: private, no-store`.
  Agora stores NO message text: the only table is `chat_read_markers` (user id, conversation id, engine message id).
- Reads are scoped to the member: with the member's own engine key when the bridge has one (`user_keys`, scope
  "member"); otherwise the bridge bot reads only the channels of groups the member is in NOW (Agora's membership,
  and only once their channel add went through) and DMs that include the member (`dm-including`; every DM includes
  the bridge bot by the realm policy, see `bridge/realm_policy.py`). The client also drops any DM whose participants
  do not include the member.
- One contact rule (`moderation.api.blocked_ids` + `reachable_ids`, one batch per request): a DM with anyone blocked
  either way, banned, deactivated, deleted, age-held or never checked is not listed (no name, avatar link, preview or
  unread count). In a group channel such a member's latest message keeps only its time (`hidden: "hidden"`, no sender
  name, no text) and their messages do not count as unread. Every reason gives the same answer. Channels of groups made
  by a switched-off feature (`groups.api.off_kinds`) are not listed until it is on again.
- Group chat and DMs are not end-to-end encrypted (the web screen keeps saying so).

## Unread state
Unread = messages after the member's read marker and after their own latest message, not sent by them, and (scope
"member" only) not flagged read by the engine. Markers move when the member opens a conversation from Agora
(`POST /chat/conversations/read`), on "mark all read", and when the member posts in the chat app (`chat.message`
from the bridge poller/webhook). Numeric engine ids never move backwards; the row is locked on Postgres. In scope
"bridge" reading a conversation inside the chat app WITHOUT replying does not clear Agora's count (the engine keeps
read flags per user and the bot cannot read the member's); `unread_source` says which applies. Counts stop at the
50 newest messages per conversation (`unread_capped: true`, shown as "50+").

## Deep links
`narrow` is the engine's hash route: `#narrow/channel/<id>-<slug>` for groups, `#narrow/dm/<other ids>-dm|group` for
DMs (the viewer's own id left out, as the engine generates them), `latest_narrow` adds `/topic/<t>/near/<id>` or
`/near/<id>`. `url` / `latest_url` are absolute when `AGORA_CHAT_PUBLIC_URL` is set (the chat app as browsers reach
it, e.g. `https://chat.example.org`), else null and the client prefixes its own chat URL. Chat notifications carry
`conversation_id` (DMs) / `channel_id` (groups) so the web links them back to the same conversation.

## Conversations inside the web app
With `AGORA_CHAT_EMBED=1` the web app opens `narrow` in a frame at `/chats/open?at=...` instead of a new tab. The browser
talks to the chat engine directly, with the engine's own session cookie from single sign-on: this module hands out no
key for it, sees no message and gains no access. How it is wired: `infra/engine-brand/README.md` "Chats inside Agora".

## Routes (under /v1, members who passed the age check, never an AI agent alone)
- `GET /chat/conversations` -> `{account, engine: ok|unreachable|no_account|unsupported, unread_source: agora|engine+agora,
  chat_url, total_unread, conversations: [{conversation_id, kind: group|dm, title, group_id, user_ids,
  membership: member|pending|failed, available, last_message: {id, at, topic, sender_name, sender_is_me, preview,
  hidden}|null, unread, unread_capped, muted, narrow, url, latest_narrow, latest_url}]}`. An unreachable engine still
  lists the groups (no previews) so the screen can show a retry. `muted`: a DM whose other people the member all muted
  in Agora (`moderation.api.muted_ids`); always false for groups (the chat bridge exposes no per-channel mute; adding
  one needs a bridge method). Previews come only from channels whose membership is `member` and DMs whose engine
  member list includes the member, whatever else the engine answers.
- `GET /chat/conversation?id=` -> the same plus `conversation`; 404 unless the member is in it.
- `GET /chat/unread` -> `{total, conversations, engine}` (navigation badge).
- `POST /chat/conversations/read` `{conversation_id, message_id}` (403 unless the member is in it); `POST /chat/read-all`.
- `GET /chat/status` -> `{account: {status: ready|pending|failed|unavailable, attempts, last_attempt_at, can_retry},
  chat_user_id: "<id>"|null, groups: [{group_id, title, membership: member|pending|failed|unavailable}]}`. `chat_user_id`
  is the member's own chat id; the web app compares it with the account the browser is signed in to before it shows an
  open conversation.
- `POST /chat/session` -> `{realm_url, email, user_id, api_key}`: the member's OWN chat key, for the Agora phone app's
  Chats tab, so it opens with the Agora sign-in and never shows the engine's log-in (session.py). Through the bridge's
  optional `member_api_key` (the engine's JWT key fetch, `AGORA_CHAT_JWT_KEY` = the engine's `JWT_AUTH_KEYS` entry).
  `Cache-Control: private, no-store`; never stored or logged; 20 per member per hour (429). 409 while the chat account
  is being set up, 503 when the server has no shared key or bridge support, 502 when the engine refuses. Plain-language
  `detail` in every case. [UNVERIFIED live: needs the engine setting deployed]
- `POST /chat/status/retry` -> re-queues the chat account (account `retry_chat_provisioning`, 30 s cooldown) and
  replays dead channel adds (`core.groups.CHAT_ADD`) for groups the member is in now. Never calls the engine itself.

## api.py
`conversation_link(db, user_id, conversation_id) -> {narrow, url} | None` (no engine call), `unread_total(db, user_id)`,
`export_user_data(db, user_id)`.

## Events
Consumes `chat.message` (moves the sender's marker), `user.deleted` (drops markers). Publishes nothing.

## Unverified against a live chat engine
`dm-including` narrow read as the bridge bot, `flags` on member-scoped reads, and the narrow URL forms on the engine
version in infra (written to Zulip 9+ `channel` URLs). Tested with `FakeChatBridge` and `httpx.MockTransport` only.
Cost: one engine read per group the member is in plus one for DMs, per list request (groups capped at 200).

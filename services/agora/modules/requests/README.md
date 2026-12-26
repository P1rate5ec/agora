# requests

Connect requests, connections, intro interviews (pair and group) and private fit ratings. All routes are human-only (`require_human`), under `/v1/requests`.

## Routes
- `POST /` {to_user_id, note, proposed_time?}: refused if self, agent target, blocked either way (moderation.api, lazy), already connected, duplicate pending (either direction), note rejected by `check_text`, or daily cap (429).
- Waiting period (`waiting.py`): after a declined request the same sender waits 30 days (`AGORA_REQUESTS_DECLINE_COOLDOWN_DAYS`; each further decline doubles it, at most a year), after their own withdrawal 7 days (`AGORA_REQUESTS_WITHDRAW_COOLDOWN_DAYS`). The refusal is 429 "You can ask again on <date>." and nothing more. It is one-way (the person who declined may reach out at any time), an accepted connection clears it, blocks are checked first, and an unasked group interview invitation follows the same rule.
- Video (`video.py`): with `AGORA_VIDEO_CALLS=0` (a server without a video service) no call link is posted or returned and the call page finds no meeting.
- The intro chat shows `proposed_time` as a plain UTC date and time.
- `GET /incoming?folder=inbox|filtered` (default inbox; items carry `folder`), `GET /outgoing`: pending requests, each with `from_display_name` and `to_display_name` (so the web app asks for no profiles). The sender never learns the folder.
- `POST /` also runs `moderation.api.can_request` (lazily, `gate.py`) after the duplicate checks: refusals are 403 with a neutral message ("This member only accepts requests from people they share a group with." for both the younger-member rule and a `groups` preference, so it never hints at age); filtered requests are stored with `folder="filtered"` and send no notification. New column `folder` (migration 31726e50a1c8).
- `POST /{id}/accept|decline` (recipient only), `POST /{id}/withdraw` (sender only). Others get 404.
- No server-side undo for decline or withdraw (2026-12-12): the sender sees `status: declined` on `GET /{id}` and the
  request leave their outgoing list at once, so restoring it would flip back to pending in front of them and reveal
  the decline. The web delays the call while its undo toast shows instead. `request_accepted` notifications carry
  `other_user_id` (the notification actor).
- On accept: Connection row, Interview row (+ `requests_interview_participants` rows), `request.accepted`, notifications, and an outbox row `requests.intro_dm` (key per interview). After commit the handler (`intro.open_intro_dm`) opens the Zulip DM via `open_dm` with 3-5 starter questions (from `profile.api.get_profile`, generic fallback) and the Agora call link, stores `Interview.conversation_id` and publishes `request.intro_opened`. The accept route commits before answering, so `interview.conversation_id` is filled when the chat engine is up and null when it is down (the worker retries; `GET /interviews` then shows it). No DM opens if the pair blocked each other meanwhile.
- Accept is idempotent: a conditional `UPDATE ... WHERE status='pending'` decides the winner; a second accept (double click, parallel) returns the same request and interview (200), never a second DM. A unique partial index (`uq_requests_pending_pair` on `pair_key` where pending) allows one pending request per pair in either direction; the daily cap is checked under a per-sender advisory lock on Postgres (migration b7c3e1d2a9f4).
- Fails closed: if the moderation module (or `can_request`) cannot be imported, sending, accepting and notes answer 503 rather than skipping block and contact-preference checks.
- `POST /interviews/{id}/rate` {good_fit, note?}: private upsert; response never reveals the other side. Participants only (404 otherwise).
- Group interviews: `POST /group-interviews` {group_id, newcomer_id} (group admin; creates a `kind="interview"` group), `GET /group-interviews/{id}/ratings` (admin; counts only), `POST /group-interviews/{id}/decide` {admit} (admin; the same decision as on the join request screen, `groups.api.decide_newcomer`: same checks and lock, and the open join request is approved or declined with it). One open interview per newcomer and group: starting again returns it (409 for an admin who is not in it). The answer to start carries `conversation_id` (null only while the chat engine is down). Members rate; newcomer does not.
- `GET /interviews`: my interviews (pair and group): id, kind, conversation_id, jitsi_url, created_at, rate_due_at, other_user_id/other_display_name (pair), my_rating_done, my_rating_due. Never the other side's rating; non-participants see nothing.
- `POST /{id}/decline` takes an optional body {note (max 300, moderated lazily via `check_text`), share_note=false}. `GET /{id}` (participants only, else 404) shows `decline_note` to the requester only if share_note was true; the decliner always sees their own. New columns `decline_note`, `decline_note_shared` on `requests_requests` (no migration exists yet; tables come from metadata create_all).
- `GET /connections` returns user ids as before; `?detail=true` returns [{user_id, display_name, conversation_id, headline, connected_at}] (conversation_id: the DM of the accepting request, null if none; headline: career stage and up to two fields as the viewer may see them via `profile.api.visible_profile`, null when empty or hidden; connected_at: when the connection was made, ISO 8601). The plain id list is unchanged.
- `GET /connections`, `DELETE /connections/{user_id}`, `POST /connections/{user_id}/follow` (social bridge follow, connections only).

## api.py
For the anonymous staff Launch figures only (`staffaudit/README.md`): `request_times(db)`: member ids, counts and times, never content.

- `reconcile_intro_dms(db) -> int`: re-queue intro DMs of open pair interviews that have none (nightly reconcile job).
`are_connected(db, a, b) -> bool`, `connections_of(db, user_id) -> list[str]`, `has_pending(db, a, b) -> bool`, `pending_with(db, user_id) -> set[str]` (everyone with an open request to or from the member, one query), `export_user_data(db, user_id) -> dict`.
Job: `service.due_ratings(db, now) -> int` reminds participants who have not rated once the interview is past due (call from a scheduler).

## Events
Publishes `request.created`, `request.accepted` {request_id, from_user_id, to_user_id, interview_id}, `request.intro_opened` {request_id, interview_id, conversation_id} (after commit, once the DM exists), `interview.rated` {rater_id, other_id, good_fit}, plus `notify` via core.
Consumes `user.deleted` {user_id} and `moderation.blocked` {blocker_id, blocked_id} (drop connection, withdraw pending).

## Config (env, not in core Settings)
`AGORA_REQUESTS_DAILY_CAP` (default 20), `AGORA_REQUESTS_RATING_DELAY_HOURS` (default 24).

## Stubbed / not done
`user.deleted` handler also deletes ratings the user gave or received.

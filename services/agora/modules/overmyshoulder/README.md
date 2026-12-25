# overmyshoulder (Over My Shoulder)

Stuck at the bench: name the instrument and a one-line problem; people who have used that instrument and are free
now get a ping in ranked waves; the first to accept gets a private video room, rear camera hinted.

Files: `service.py` (what people do to a request), `waves.py` (dispatch and expiry), `session.py` (the call, rating,
report, fallbacks), `registry.py` (helpers), `safety.py` (blocks, bans, deletion), `state.py` (shared
compare-and-set transitions), `dispatch.py` (ranking), `views.py`, `jitsi.py`.

## Helper registry
`PUT /helper`: free-text skills (`"Zeiss LSM 880, confocal"`) + instrument list -> normalised tags, languages, IANA
timezone, availability windows in local time (`[{days:[0..6 Mon=0], start:"HH:MM", end:"HH:MM"}]`, may cross
midnight), plus evidence from imported works (`integrations.api.works_for`).
`POST /helper/on-call {minutes}`: "on call now", expires by itself (max 240 min, 0 = off).
`DELETE /helper` removes the profile and lets go of pings still waiting for that person.

## Dispatch
Candidates: active human helpers whose tags match, who are on call or inside a window now in their local time,
share a language with the request (if given), may be reached by the requester (`moderation.api.may_reach`, no block
either way), have not paused or turned off `overmyshoulder.ping` notifications, and were not asked before.
Waves of 3 every 2/5/15 min for high/normal/low urgency, at most 4 waves; pings from earlier waves stay open until
the request closes. If everyone asked has declined, the next wave goes out at once. Nobody left -> `unanswered`.
When a matched helper steps back or does not show up, the waves start again and also reach helpers who were asked
before but had no chance to answer because someone else was faster; a helper who declined is not asked again.
When a request closes, unanswered ping notifications (and their queued pushes) are withdrawn. Rate limit 5/hour.
The first accept wins: every state change is one conditional UPDATE, so two accepts, two workers or a worker and a
page load cannot both apply.

## Session
Room names are random (`oms-<32 hex>`), new for every match and dropped when the session ends. Each of the two people
must first agree to the on-camera notice (`POST /requests/{id}/camera-notice`, or `camera_notice: true` on accept),
then gets their own short-lived signed link (`AGORA_JITSI_TOKEN_MINUTES`, default 20; requester moderates) with
`Cache-Control: no-store`. Every join re-checks that both accounts are active and not blocked. In production without
`AGORA_JITSI_APP_SECRET` no request can be made and no link is given ("Video calls are not set up"). Without the
secret in dev the link is unsigned.
Recording is off unless both consent; a change applies the next time each person opens the call.
A session nobody marked done is closed after 4 hours.

Block, ban, deactivation, scheduled deletion or age hold end the live session and take back pings; account deletion
also erases the helper profile and the request texts.

## Routes (`/v1/overmyshoulder`)
| Method | Path | Who |
|---|---|---|
| GET | `/notices` | anyone |
| PUT/GET/DELETE | `/helper` | me (PUT/DELETE human) |
| POST | `/helper/on-call` `{minutes}` | me |
| POST | `/requests` `{instrument, problem, urgency, languages}` | member |
| GET | `/requests/mine`, `/pings`, `/helped` | me (my requests; open pings and my live sessions; my past sessions) |
| GET | `/requests/{id}` | requester, helper, pinged helpers (never told who asked); others 404 |
| POST | `/requests/{id}/accept` `{camera_notice}` / `decline` | pinged helper (first wins, 409 after) |
| POST | `/requests/{id}/camera-notice`, GET `/requests/{id}/session` | requester or helper |
| POST | `/requests/{id}/recording-consent` `{consent}`, `/complete` | requester or helper |
| POST | `/requests/{id}/leave` | helper: step back, others are asked |
| POST | `/requests/{id}/no-show` | requester: ask others; counts against the helper only if they never opened the call |
| POST | `/requests/{id}/cancel` | requester |
| POST | `/requests/{id}/rate` `{stars, note, give_assist}` | each side once, after completion |
| POST | `/requests/{id}/report` `{reason, details}` | requester, helper or a pinged helper; the server picks the target. From someone only asked it is filed without the reporter, whose "my reports" would name the person |
| GET | `/requests/{id}/fallbacks` | requester |
| POST | `/requests/{id}/fallback/secondopinion` | requester, once, while nobody has picked up |

`rate` answers `thanks: "sent" | "unavailable" | "failed" | null`. The thank-you (assists, shown on the helper's
profile) names the instrument and never includes the private note.

## `api.py`
- `request_help(db, requester_id, instrument, problem, urgency="normal", languages=None) -> dict`
- `status(db, request_id) -> dict` (no permission check), `advance_due(db, now=None) -> int` (worker: waves, expiry)
- `request_view(req, viewer_id=None)`, `helper_view(helper)`, `export_user_data(db, user_id)`, `delete_user_data(db, user_id)`

## Events
Publishes `overmyshoulder.requested|matched|unanswered|completed|no_show|cancelled` `{request_id, requester_id,
helper_id, actor_id, state}`; notify kinds `overmyshoulder.ping|matched|unanswered|left|cancelled|completed`.
Consumes `moderation.blocked`, `user.banned|deactivated|deleted`, `account.deletion_scheduled`, `account.age_hold`.
While the module is off these handlers do not run; the join checks do not depend on them.

## Not done
An AI first look at a photo and photo upload; posting overnight; detecting that a helper actually entered the call
(opening the call is what is recorded); Missing Piece conversion returns the payload only; quiet hours delay the push
(notifications does that) but dispatch does not yet skip a helper who is inside them.

## Retention
Finished requests, their pings and ratings are deleted 90 days after their last change (`overmyshoulder.purge_expired`,
also while the module is off). Account deletion replaces the member's id everywhere with a nameless marker.

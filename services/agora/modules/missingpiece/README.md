# missingpiece

Reverse matching (problem first), the Opportunities team builder and Replicate This. Screens: `/missing-piece`,
`/opportunities`, `/replicate` (`web/src/components/missingpiece/`).

## Who may be contacted (`contact.py`, one rule for pings, referrals, team matches and team invites)
Asked again at the moment of contact, not only when the list was made: an active human whom the release manifest lets use
the module, who has pings on, accepts requests from the author at once (`moderation.api.can_request`), has not blocked or
muted them (nor the reverse) and has no muted word in the text. At most 3 asks (requests and team asks together) and
3 team invites per person per rolling 7 days, counted under an advisory lock so that parallel requests cannot go over. Names are shown only
when the profile rules let the reader see them.

## Missing Piece
- Post (humans only; 5 a day, 10 open): title, description, skills, field, offers (acknowledgement, coauthorship,
  skill_swap; `paid` only while escrow is available, 18+), visibility `targeted` (default: only people who were asked can
  read it) or `board`. Text goes through `moderation.api.check_text`.
- The best 5 matches are asked. `missingpiece.widen_due` (hourly) asks 5 more after 72 h without an offer, 4 waves at most.
- An asked person helps, declines (the author sees counts only) or suggests someone (3 per request, 5 a day; one neutral
  answer whatever the reason a person cannot be asked). Any member can offer on a board request. Taking an offer back is final.
- The author sends a connect request (`requests.api`, with all its checks) or invites the helper to a
  group they run (`groups.api.offer_invite`; the helper joins only by accepting).
- Closing records who helped and whether it worked (solved, partly, not_solved). `missingpiece.follow_up` (daily) reminds
  the author after 7 days and closes a request after 60.
- `GET /metrics` (moderators): counts only, e.g. how many requests got a useful outcome within 7 days.

## Opportunities and Replicate This
- Calls are ordered by closeness to the reader's profile. A team is a new group; each invited match joins only on accepting.
- Suggestions by name come from public profiles only. `POST /opportunities/{id}/ask` (`asks.py`) asks the best 5 others in
  private (15 per call, 5 more after 72 h, once per person). The asker sees a count, and the name of whoever says "I'm
  interested"; those people can then be invited. A person who declines is never named, to anyone.
- A block between two other people never changes an answer to the one who forms the team: it is applied when the second of
  them accepts. Refused tries count toward the daily limits (committed before the check).
- A replication challenge gets the badge `reproducible` when `required_agreeing` (2 or more) independent members report
  `replicated`. Independent: no shared papers with the owner, unverified ones included; if that cannot be checked
  (or never was: older reports), the report is shown but does not count. One report per person. The badge says nothing about who wrote the work.

## Routes (`/v1/missingpiece`; lists take `limit`, `offset`)
- `POST /requests`, `GET /requests/mine|/board|/inbox|/requests/{id}`, `POST /requests/{id}/respond` {response, note},
  `POST /requests/{id}/refer` {user_id}, `GET /requests/{id}/helpers`, `GET|POST /requests/{id}/helpers/{uid}/connect`
  (GET: suggested words, nothing is sent), `POST /requests/{id}/helpers/{uid}/invite` {group_id},
  `POST /requests/{id}/close` {helper_id?, outcome?, note}, `GET|PUT /settings`, `GET /metrics`
- `POST|GET /opportunities`, `GET /opportunities/mine`, `GET /opportunities/{id}/matches`, `POST /opportunities/{id}/team`
  {user_ids, name, group_id?} (a team already made for this call), `POST /opportunities/{id}/close`, `GET|POST /opportunities/{id}/ask`,
  `GET /team-asks`, `GET /team-asks/sent`, `POST /team-asks/{id}/answer` {interested}, `GET /teams`, `GET /team-invites`, `POST /team-invites/{id}/answer`
- `POST|GET /replications` (`mine=true`), `GET /replications/{id}`, `POST /replications/{id}/results|close`,
  `POST /replications/results/{rid}/respond`

## api.py, jobs, events
- `badges_for(db, subject_kind, subject_id)`, `widen_due(db, now=None)`, `follow_up`, `export_user_data`, `delete_user_data`
- Publishes `missingpiece.resolved` {request_id, author_id, helper_id}; consumes `user.deleted`.
- Notifications (neutral text, ids in `data`): `missingpiece.ping|helper|connect|invited|thanks|followup` (request_id),
  `team_invite|team_answer` (invite_id), `team_ask|team_interest` (ask_id, opportunity_id), `replication_result|replication_response` (challenge_id).

Agents cannot post, answer, invite or report. An offer is a promise between members, not a contract.

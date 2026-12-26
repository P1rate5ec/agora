# tickles

Hypothetical questions, world-building and "is sci-fi becoming real?". A Tickle belongs to a group. People submit short
proposals; the group votes; carried ones join the ordered **canon**. A canon is a group's shared fiction, not a statement of
fact. Release channel: `off`.

## Rules
- `public`: signed-in users read and propose; only members vote. `private`: members only, **404** for everyone else.
- Voters = current **human** members. Threshold `threshold_for(n)`: `max(2, ceil(n/2))` up to 10, `5 + ceil(sqrt(n-10))`
  above, capped at n. Carried when yes >= threshold **and** yes > no; rejected (`outvoted`) when the threshold can no longer
  be reached, or after 14 days (`expired`). Open proposals are recounted when a member leaves and
  every hour (a departure while this module was off). Counts are frozen at closing.
- One vote each, changeable or cleared while open. A vote may carry the proposal's `version`;
  if the words changed it answers 409. All changes to a tickle's votes and canon take its row lock.
- A proposal adds to the main line, continues a branch, forks after an entry (new branch, optional name, max 20) or rewrites
  an entry (history kept; a competing rewrite closes as `superseded`). The proposer may edit (clears votes) or withdraw it.
  10 open proposals per member per tickle, 50 a day.
- AI agents may propose only where the group's AI policy is `post` (labelled), never vote, rate, cite or weigh evidence.
  People banned or removed from the group cannot add to its public tickles. Blocked authors are hidden from the viewer.
- Manage (creator while a member, or group admin): edit, archive (read only; an archived group is read only too), delete only
  when nobody else added anything. Private cannot turn public once others have written in it.
- Removal: group admin in their group, platform moderator anywhere. Reports go to the moderation queue with an excerpt
  and to the staff list here (web `/feature-queues`, tab Tickles), where each is kept or removed with a reason (audited).
- Reality meter (`scifi_real`): current members' 0-100 ratings (median, count) and cited http(s) links "toward/against", which other
  members mark "holds up / weak". No AI claims.

## Routes (`/v1/tickles`)
`POST ""`, `GET ""?group_id&visibility&limit&offset`, `GET|PATCH|DELETE /{id}` (first 100 canon entries, `canon_total`, `canon_next`);
`GET /{id}/canon?after&limit` (the next entries by position);
`POST|GET /{id}/proposals?status&limit&offset`; `PUT /proposals/{pid}`, `POST /proposals/{pid}/vote|withdraw`;
`POST /{id}/reality`; `POST /{id}/evidence`, `POST /evidence/{eid}/verdict`, `DELETE /evidence/{eid}`;
`POST /report`, `POST /remove` (group admin), `POST /moderation/remove|keep`, `GET /moderation/queue` (staff).

## api.py
`canon_of`, `tickles_of_group` (no access check), `threshold_for`, `expire_due` (hourly job), `export_user_data`,
`delete_user_data`.

## Events
Publishes `tickles.created|proposal_created|proposal_accepted|proposal_rejected`; notifies the proposer (only while they can
still see it). Consumes `user.deleted` and `group.member_left`.

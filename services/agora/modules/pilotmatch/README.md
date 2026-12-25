# pilotmatch

Makers of research tools meet groups ("labs") that want to try them, with the terms agreed first. Not legal advice.
Screens: `/pilot-match` (`web/src/components/pilotmatch/`).

- Pilot: tool, field, method, requirements, time needed, offers (`free_access`, `coauthorship`, `payment_minor` in US cents,
  `support`), data terms (`where_data_stays`, `evaluation`: none|score|neutral_ground), 1 to 20 `target_labs`, window.
  draft → open → closed; only a draft can be edited. All text goes through `moderation.api.check_text`.
- Matching (`matching.py`): only groups whose admin opted in (`monthly_cap` invites a month, counted safely when pilots open
  at the same time), by fit with the group and its members' work. Never the maker's own groups or ones with a block between
  an admin and the maker. Opening again fills free places.
- Answer: a human admin of the group accepts the terms (`accept_terms: true`); a copy with SHA-256 is kept for both sides.
  Unanswered invites end after 14 days, at the end of the window, or when the pilot closes.
- Payment is refused while escrow is off (`GET /options`). When on: 18+, and accepting creates a draft deal that both sides
  still sign: the maker is the buyer, the admin who accepted for the lab the seller. Free pilots make no deal. If no deal could be made the pilot goes on and `payment_set_up` is false.
- Privacy: the maker sees counts, and a lab's name only after it accepted, never its
  members or who acted (notices carry no actor). A deal, when there is one, names its two parties to each other. Check-ins and feedback are for
  maker and lab; only a verdict the lab publishes is public, and it can be taken back.

Routes (`/v1/pilotmatch`): `GET /options`, `GET /groups` (the ones I run), `GET|PUT /groups/{gid}/optin`, `POST /pilots`,
`GET /pilots/mine`, `GET|PUT /pilots/{id}`, `POST /pilots/{id}/open|close`, `GET /pilots/{id}/verdicts`, `GET /verdicts`,
`GET /inbox`, `GET /invites/{id}`, `POST /invites/{id}/accept|decline`, `GET|POST /invites/{id}/checkins`,
`GET|POST /invites/{id}/feedback`, `GET /metrics` (moderators, counts only).

`api.py`: `export_user_data`, `delete_user_data`, and the daily job `pilotmatch.tick` (ends stale invites, reminds labs before
the window ends). Publishes `pilotmatch.accepted`; consumes `user.deleted`.
Notifications: `pilotmatch.invite|reminder` (invite_id, for the lab), `accepted|checkin|feedback` (also pilot_id, for the maker).

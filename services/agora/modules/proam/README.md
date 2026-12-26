# proam: Pro-Am Bridge (skilled amateurs take on researchers' observation, build, data and recording requests)

Researchers post what they need and exactly what to send back; amateurs with equipment offer, do it and get the credit
that was promised. No leaderboards or rankings of people. Not legal advice and not an ethics approval. Paid requests only
ever make a **draft sandbox** escrow deal: no money is charged, held or paid. Web screen: `/pro-am`.

## Routes (`/v1/proam`; lists take `limit` 1-200, `offset`)
Profile
- `PUT/GET /profile` (skills, equipment rows, coarse region, bio, visible), `GET /profiles/{user_id}` (404 if hidden or the
  pair may not reach each other; notes and never-reviewed submissions are only shown to the owner).

Requests
- `POST /requests`, `PUT /requests/{id}` (only while nobody has a live offer), `POST /requests/{id}/close`,
  `POST /requests/{id}/deadline`.
- `GET /requests?region=&equipment=&kind=&q=` (open, not past deadline, best fit first), `GET /requests/mine`,
  `GET /requests/{id}` (owner; anyone while open; someone with an offer on it, unless its text is held or stopped).
- `GET /requests/{id}/claims|submissions|matches` (requester only; no matches until the request is open).

Offers and data
- `POST /requests/{id}/claim`, `GET /claims/mine` (timeline: request, status, last submission, what can be done).
- `POST /claims/{id}/decide` (requester chooses or declines), `/release` (requester frees a quiet helper),
  `/withdraw` (amateur; unaccepted data is erased), `/payment-draft` (make a missing test draft).
- `POST /claims/{id}/submissions`; `POST /submissions/{id}/decide` (turning down needs a reason),
  `/withdraw` (take back unaccepted data), `/credit` (record credit that could not be recorded).

Staff (a human moderator): `GET /review-queue`, `POST /review-queue/{id}` {accept, note}. Nobody reviews their own request.
`accept: false` also takes down an already open request.

## Rules
- **Safety check** (`rules.py`): declared hazard / human-subject / protected-species boxes, or a keyword in the title,
  specs, safety notes, skills, field names, units or choices (also privacy/law words and the moderation text filter) holds
  the request (`pending_review`) and files a moderation report. It errs towards review; it is a safety net, not a
  guarantee. A stopped or still-held request goes back to staff after any edit.
- **Location** (`location.py`): region only. Coordinates, plus codes, three-word addresses, street addresses, postal codes
  and map links are refused in profile text, offer notes, submission values, notes and links; data fields that ask for a
  place more exact than `region` are refused; only the fields asked for (plus `region`) are stored. It cannot see inside
  linked files: the screen warns that photos often carry GPS data.
- **Who**: every write needs a person who passed the age check (AI agents cannot). Visibility and offers follow
  `moderation.api.may_reach` (blocks both ways, banned accounts, younger-member rule). Paid: 18+ on both sides.
- **Places**: pending, chosen and accepted offers count against `max_takers`.
- **Credit**: exactly the promised type, on acceptance. `co_authorship` is written to the ledger only when both are in the
  researcher's group; `assists` goes through `assists.api.give`. If that fails the record says so and can be retried.
  A block after data was sent does not remove the researcher's ability to accept it (no note or notice passes).
- **Time**: request deadline closes offers (`expired`); a turned-down submission can be resent for 7 days; offers
  unanswered for 30 days lapse; unchecked data: reminders at 7 and 14 days, after 30 days marked `unreviewed` (the
  amateur gets a record of having sent it, not the promised credit; the researcher can still accept it).
- **Daily limits** per member: 20 requests, 30 offers, 60 submissions.
- **State changes** lock the request row; partial unique indexes allow one live offer per person and request, one open
  submission per offer and one credit per person and request.

## api.py
`hobbyist_tier(db, user_id)` (newcomer 0, contributor 1+, regular 5+, trusted 15+ accepted), `export_user_data`,
`delete_user_data`, `PERIODIC_JOBS` (`proam.tick`, hourly: expiry, lapses, reminders).

## Events
Publishes `proam.request_created`, `proam.accepted`, notifications `proam.*`. Consumes `user.deleted`: profile, notes,
links, unaccepted data and credits removed; accepted data stays with the study without a name; their own requests close and
their text is blanked (title kept for others' records).

Notifications carry `data.link` (`/pro-am?tab=requests` for the researcher, `?tab=work` for the helper). An Assist
refused by Assists (for example one thank-you per pair a week) is recorded as not sent and can be retried.
Live walk: `web/e2e/collab/pro-am.live.mjs`.

## Not here
No image upload (links only). No dispute path beyond send back / resend / take back. A test payment draft that is no
longer wanted stays in Escrow as an unsigned draft (escrow has no cancel in its `api.py`).

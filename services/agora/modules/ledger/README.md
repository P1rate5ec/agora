# ledger: contributions and collaboration agreements

Two records a group keeps about its work: who did what (append-only, checked by the others, exported as CRediT), and what
everybody agreed (plain-language agreement, versioned, signed by every person, sealed). Neither is legal advice and an
agreement here may not be a binding contract; the text says so wherever it is shown.

## Contributions
- Entries are never edited or removed. A mistake is **corrected** (new row with `corrects_id`, one correction per entry) or
  **taken back** by its author; both stay visible and stop counting. Deleting an account empties that person's text, links and
  hashes and shows "Former member"; kind and date stay because the others' credit depends on them.
- Other members **confirm** or **dispute** an entry (with a note) and may change their answer. `disputed` = at least as many disputes
  as confirmations. The author is told about a dispute; people who had checked an entry are told when it is corrected.
- Status: `unconfirmed | confirmed | disputed | superseded` (`superseded` + `retracted: true` = taken back).
- Members' links must be http(s); dates cannot be in the future. `date` is what the
  author states and may lie in the past; `logged_at` is when Agora wrote the entry down and nobody can choose it. Unknown ids answer like other groups' ids.

## Agreements
`draft -> proposed -> active -> superseded`, `withdrawn` for a draft that was dropped; the agreement is `ended` at any time by a party.
- Proposing fixes the text and the parties (every human member then). `content_sha256` is the fingerprint of title, text,
  authorship order and parties; a signer must send the one they read: 400 without it, 409 when it differs.
- Everybody signs -> the version is in force, the exact record is kept (`sealed_text`) and sealed. The previous version stays in force
  until then. A party can ask for changes (`withdraw` + reason): back to draft, signatures discarded, everyone told.
- Someone leaves while signatures are missing -> back to draft, others told (it could never complete). Someone joins or leaves
  after signing -> `membership_changes` says so; amend to include them.
- Who signed keeps reading the versions they signed after leaving the group, nothing newer, and not how or why it was ended later.
- Changes take the agreement's row lock, so simultaneous signatures all count and activation happens once.
- Text over the limit is refused, never cut. An archived group is read-only. Propose and sign are for adults (18+), humans only.

## api.py
- `log_contribution(db, group_id, subject_id, user_id, kind, description, links=None, hashes=None, on=None) -> dict`
- `contributions_for(db, subject_kind, subject_id) -> list[dict]` (caller filters by viewer: entries are group-private)
- `credit_statement(db, group_id, subject_id) -> {authors, roles, statement, confirmed, unconfirmed, disputed, ...}`
- `authorship_order(db, group_id) -> list[user id]`; `export_user_data(db, user_id)`; `delete_user_data(db, user_id)`

## Routes (under /v1/ledger)
- `GET /agreements/template`; `POST /agreements`; `GET /groups/{gid}/agreements`; `GET /agreements/signed` (also groups I left)
- `GET|PATCH /agreements/{id}`; `GET /agreements/{id}/diff?old&new`; `GET /agreements/{id}/versions/{n}/document`
- `POST /agreements/{id}/propose | sign | withdraw | amend | end`
- `POST /contributions`; `POST /contributions/{id}/review | retract`
- `GET /groups/{gid}/contributions?subject_id&user_id&order&limit&offset`; `GET /groups/{gid}/subjects`; `GET /groups/{gid}/summary`
- `GET /groups/{gid}/credit?subject_id`; `GET /groups/{gid}/credit-export?subject_id&format=text|json|jats`
- `GET /groups/{gid}/credit-mapping`; `PUT /groups/{gid}/credit-mapping/{kind}` (group admin)

## Events
Publishes `ledger.contribution_logged | contribution_disputed | contribution_retracted | agreement_proposed | agreement_active |
agreement_ended`. Consumes `group.member_left`, `user.deleted`.

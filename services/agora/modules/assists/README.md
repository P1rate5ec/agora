# assists

A signed, specific thank-you for whoever unblocked you ("citations count goals, this counts assists"). No score, no
leaderboard. Screens: `/assists` (write, received, written), `/assists/{id}` (check the seal), the block on a profile;
phone app: Tools > Assists.

## Rules
- Writer: a member in good standing who passed the age check and is not an AI agent. This is what "verified human"
  means here: Agora does not check anyone's identity. The receiver must be a person the writer may reach
  (`moderation.api.may_reach`); a missing, blocked, agent or gone receiver all answer the same 404.
- Text 40-1500 characters, checked by `moderation.api.check_text`; control and text-direction characters are refused.
  Link: a web address with a public host name, or a DOI.
- `context_kind` (optional): `paper`, `project`, `missingpiece`, `secondopinion`, `other`, `favorloops`, `coldread`,
  `overmyshoulder`, `outside_ear`, `grantshelf`, `proam_request`. Values are only ever added.
- Sealed: canonical JSON (sorted keys) goes to `seal.api.seal_payload` owned by the writer; `sha256` and `seal_id`
  are stored. Checking compares the sealed copy with its fingerprint, with the seal, and with what Agora shows.
- While unanswered the writer may correct it (at most 5 times; sealed again) or withdraw it (words erased; it still
  counts toward the limits). Accepting can carry the `sha256` the receiver read, and is refused if the text changed.
- The receiver accepts or declines, and chooses whether it shows on their profile (hidden unless they say so), and can
  change that later. The writer is not told whether it shows.
- Limits: 5 per writer per 24 h (429), one per writer and receiver per 7 days (409). On Postgres an advisory lock per
  person makes simultaneous requests obey them.
- Anti-gaming: a thank-you back within 30 days flags both `reciprocal` (weight 0.25); members of a shared group are
  `same_group` (weight 0.5). The weight only travels on `assists.accepted`; it is never shown to members.
- A writer the receiver muted or restricted: nothing is refused, but no notification and no unanswered row is shown.
- Profile block: only accepted rows the receiver shows, from writers who can still be reached and are not blocked with
  the receiver or the viewer. No weights, flags, context ids or group information.
- `outside_ear` thank-yous name the writer to the receiver only; on a profile they read "A member" / "other" and third
  parties cannot open their proof.
- Account deletion removes every thank-you the person wrote or received, so it also leaves the other side's profile.

## api.py
- `give(db, giver_id, receiver_id, text, context_kind=None, context_id=None, link=None) -> dict` (the full row; raises
  HTTPException 400/403/404/409/429)
- `summary_for(db, user_id, viewer_id=None) -> dict` (`user_id`, `count`, `by_kind`, `by_giver_field`, `recent`, `note`)
- `verify(db, assist_id) -> dict` (no permission check), `export_user_data(db, user_id)`, `delete_user_data(db, user_id)`

## Routes (/v1/assists)
POST `` give; GET `/limits`; GET `/received`, `/given` (`limit` <= 100, `offset`); GET `/me/export`;
GET `/user/{id}` profile block (`limit`, `offset`); PATCH `/{id}` correct; POST `/{id}/withdraw`;
POST `/{id}/respond` {accept, visible=false, sha256?}; POST `/{id}/visibility`; GET `/{id}/verify` and
POST `/{id}/check` {text} (writer, receiver, or anyone once it shows on the profile).

## Events
Publishes `assists.given`, `assists.accepted` (payload adds `weight`, `same_group`, `reciprocal`; the reputation module
credits the receiver on it), `assists.declined`, `assists.withdrawn` (all with `assist_id`, `giver_id`, `receiver_id`).
Notifies the receiver (`assist.received`) and, on accept, the writer (`assist.accepted`). Consumes `user.deleted`.

## Without the seal module
The fingerprint is still stored; `seal_id` is null and the check says there is no time stamp.

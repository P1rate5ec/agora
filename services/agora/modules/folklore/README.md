# folklore: The Folklore File

What insiders of a field, method, instrument, process, venue, funder or organisation all know and nobody writes
down. A statement becomes visible to signed-in members only when enough **independent verified insiders** confirm it.

**Feature flag `AGORA_FLAG_FOLKLORE` (default OFF).** Needs a lawyer's review (defamation, pile-ons) before launch;
listed in `docs/NEEDS_HUMAN.md`. When off, every route returns 404 `{"detail": "feature not enabled"}`.

## Rules
- **Insider** of a scope = the whole scope name appears inside ONE piece of *verified* evidence: a title, topic name
  or field of a work matched to the member's signed-in ORCID iD (`integrations.api.works_for`, not `unverified`), or
  a shown persona badge. The self-declared profile does not count.
- **Submit** (`scope_kind` in field|method|instrument|process|venue|funder|organisation): only insiders; 5/day (checked before the name check, whose
  answer would otherwise tell anyone for free whether a name is a member's);
  `moderation.api.check_text`; the same statement twice is refused; statements about **named individuals are
  rejected** (honorifics, @handles, e-mails, "X's lab", capitalised pairs in any alphabet that are not organisation
  words or the verified scope name, and members' full names in any case). `checks.py`: a tripwire, not a guarantee.
- **Review**: up to 40 other insiders are asked privately, excluding anyone tied to the submitter (shared current
  group, co-authorship). The daily job asks people who became insiders later. Reviewers vote confirm / dispute /
  abstain, blind to counts and to the submitter.
- **Visible** when independent confirmations >= K (`AGORA_FOLKLORE_K`, default 5, minimum 3) and
  disputes / (confirms + disputes) < 0.34. Tied confirmers count once. Votes of banned, deactivated or since-tied
  accounts do not count.
- **Batch only**: a vote never changes a status; `run_maintenance` (daily; also `POST /admin/maintenance`) does and
  tells the writer.
- **Decay and expiry**: votes older than 365 days stop counting; a visible entry below the bar is `stale` (hidden)
  and its confirmers are asked again. A statement never confirmed within a year, or unconfirmed for two years after
  its last confirmation, is `expired`.
- **Shown**: text, scope, a confirmation band (`5-9`, `10-24`, `25+`) and last-confirmed month. Never who. The writer
  also learns, yes or no, whether enough insiders could be asked.
- **Report/takedown**: a member can report a visible entry once (10/day; `moderation.api.report`, target
  `folklore_statement:<id>`); 3 open reports hide it until a moderator chooses `takedown` or `restore`. Restore
  puts it back where it was and closes those reports, so the same accounts cannot hide it again. Writers can
  withdraw (not after a takedown).

## Routes (`/v1/folklore`, members only; agents get 403)
`GET /scopes` · `POST /statements` · `GET /statements/mine` · `POST /statements/{id}/withdraw` · `GET /reviews` ·
`POST /reviews/{id}` `{vote}` · `GET /entries?scope_kind=&scope_name=&q=&offset=` · `POST /entries/{id}/report` ·
moderators: `POST /admin/statements/{id}` `{action: takedown|restore}` · `POST /admin/maintenance`
· `GET /admin/statements?status=hidden|taken_down` (no submitter, no reporter)

## api.py
- `flag_enabled() -> bool`
- `visible_entries(db, scope_kind="", scope_name="") -> list[dict]`
- `run_maintenance(db) -> {"checked", "changed"}` (daily job)
- `export_user_data(db, user_id) -> dict` (own statements, votes, reports)
- `delete_user_data(db, user_id)`

## Events
Publishes none of its own; notifications via `agora.core.notify` (`folklore.review`, `folklore.reconfirm`, `folklore.status` to the writer).
Consumes `user.deleted` (deletes own statements with their reviews, own votes and reports).

## Threat model
Protected: submitter and reviewer identities are never in any response (entries, reviews, own statements); reviewers
cannot see counts; any id a caller may not act on answers the same `404 {"detail":"not found"}` as a missing id;
batch status changes blunt vote-timing inference; ties-based clustering blunts one lab stuffing confirmations.

NOT protected:
- Text can still identify or harm someone despite the name heuristic (descriptions, nicknames, lowercase names).
  The heuristic is a tripwire, not a guarantee: moderation and legal review are required.
- In a tiny scope, a submitter who knows the few insiders can guess who confirmed.
- Ties are only what Agora can detect (groups, imported co-authorship). Friends, same-department colleagues and
  sock-puppet accounts with imported works are not detected.
- A consensus can be wrong; the band shows agreement, not truth. Decay mitigates freezing.
- Agora operators can see who submitted and voted in the database.
- Reviewer selection scans users in Python (fine for launch scale; needs an index-backed insider table later).

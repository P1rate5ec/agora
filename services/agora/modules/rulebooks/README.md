# rulebooks: group rulebooks for who owns what

**Plainly: a rulebook is an agreement between the members of a group about default ownership shares. It is not
law, not legal advice, and it cannot override the rights of a university, employer or funder (employment
contracts, IP policies, grant terms).** Responses that show a rulebook carry `statement` saying so. This is the
realistic form of the "regulation systems" idea (docs/spec/locked-ideas.md, The IP system > Charters).

Two switches, both off: release channel `rulebooks` in `release_manifest.json` (off: routes 404, handlers do not
run, `api.py` calls raise `FeatureUnavailable` except export and deletion) and the flag `AGORA_FLAG_RULEBOOKS=1`
(off: routes 404; it needs legal review). The web screen is `/rulebooks` (`?group=<id>` opens one group; notices link there).

## Templates
- `equal`: every current human member gets an equal share.
- `by_contribution`: shares follow counted `ledger.api.contributions_for(project)` entries (superseded and disputed
  entries are not counted), optional `kind_weights` {kind: 0..100}. No project chosen, nothing counted or ledger
  switched off: equal shares, and `notes` says why. Any other ledger error is raised, never turned into equal shares.
- `lab_owned`: `lab_name` holds the claim (10000 bps); ledger contributors (or all members) are listed as named
  contributors who must co-sign the title.
- `funder_first`: `funder_name` takes `funder_bps` (1..10000), the rest is split by contribution. At 10000 the people
  who did the work are listed as contributors.

Common settings: `objection_days` (1..90, default 14), `exit_rule`, `notice`. All settings are checked when the
change is proposed; unknown ones are refused.

Shares use largest remainder with ties broken by user id: always exactly 10000, deterministic. AI agents never own:
their ledger entries count for their owner, and are dropped if there is no human owner. Deleted accounts get nothing.

`exit_rule`, fixed at the moment someone leaves: `keep_existing` (default) keeps their existing shares and their past
ledger entries still count; `existing_only` keeps existing shares and leaves them out of future defaults. Rejoining
lifts the exclusion. Neither rule changes a title that already exists.

## Flow
1. A member proposes. One vote can be open per group. The proposer or a group admin can withdraw it,
   which also cancels its vote in governance.
2. The group votes under its charter (governance). Passing activates it and supersedes the previous version. Failing
   or missing quorum marks it `rejected`. Only the vote this module opened can adopt it; an older version never
   replaces a newer one; an archived group adopts nothing (`not_applied`).
3. When a group registers a Title without owners (`ipregistry.api.create_title(..., group_id=g, owners=None)`),
   ipregistry calls `rulebooks.api.default_owners` and stores the rulebook id, version and objection deadline on the
   title. Members are told. Defaults are claims "asserted, not confirmed" until every listed person co-signs.
4. Any member may object inside the window (the last instant counts), once per title, and may withdraw. The first
   objection opens a dispute on the title; later ones are recorded beside it. If no dispute can be opened (the
   objector is the only party) the objection is still recorded and admins are told. Withdrawing does not close a
   dispute that was opened.
5. A group admin may record that a research office (or similar) acknowledged a version. Agora does not check it.

## Routes (/v1/rulebooks, members only; anyone else gets 404)
- `GET /templates`
- `GET /groups/{gid}?offset=` in force, open proposal, history (50 a page), `my_role`
- `POST /groups/{gid}/propose` {template, params} (human)
- `POST /groups/{gid}/rulebooks/{rid}/withdraw` (human; proposer or admin)
- `GET /groups/{gid}/preview?subject_id=` default owners now, with names
- `POST /groups/{gid}/preview` {template, params, subject_id} now and as proposed; saves nothing
- `POST /groups/{gid}/rulebooks/{rid}/acknowledgements` {office, statement, acknowledged_on};
  `DELETE /groups/{gid}/acknowledgements/{aid}` (human admin)
- `GET /groups/{gid}/titles?offset=` titles whose owners a rulebook set (20 a page)
- `POST /titles/{tid}/object` {reason}; `DELETE /titles/{tid}/object` (human)

Names of blocked or unreachable people show as "A member".

## api.py
- `default_owners(db, group_id, subject_id=None) -> dict | None` {owners, contributor_ids, rulebook_id, template,
  version, notice, notes, objection_until, statement}. None without a rulebook or without anyone who could own.
- `active_rulebook(db, group_id) -> dict | None`
- `export_user_data(db, user_id) -> dict`, `delete_user_data(db, user_id)`; `STATEMENT`, `TEMPLATES`

## Events
Publishes `rulebooks.adopted` {group_id, rulebook_id, template, version}. Consumes `governance.vote_closed`,
`ipregistry.title_created`, `group.member_left`, `group.member_joined`, `user.deleted`.

## Not done
Template texts are not lawyer-drafted. An acknowledgement is a note, not a research-office signature or approval
workflow. Exit rules do not change existing titles (that would need the leaver's signature); buy-outs are not
modelled. Titles registered before this module recorded them are not listed. A vote notice ("Vote opened") comes from
governance and opens its page, not `/rulebooks`.

Live walk with real members: `web/e2e/collab/rulebooks.live.mjs`.

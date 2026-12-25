# makingof: The Making Of

One tap drafts the true, timestamped story behind a paper from evidence Agora already holds for the group
(locked-ideas Round 2 #12). Authors edit and approve; then it is posted to the feed through the social bridge, or kept private.

## Timeline sources (`timeline.py`, each lazily imported and optional; a missing source is reported, never fatal)
- publishing: manuscript versions, the version seal and its timestamp, review events (no reviewer identity), preprint DOI
  (`publishing.api.manuscript_facts`)
- ledger: contribution entries for the paper's subject (`ledger.api.contributions_for`); disputed/superseded left out
- ipregistry: records matching hashes found in the ledger and the manuscript versions (`records_for_hash`, visible to the requester)
- group milestones from the event log (`group.created`, `publishing.preprint_posted`, `paperroom.*` with this group_id);
  a paper's story leaves out the preprints of the group's other papers
- private evidence, ONLY with the owner's per-item opt-in for this group: vault entries (timestamp only, never content or
  title) and feed dead ends (title only, never body). Revoking removes the item from open drafts.

## Drafting rules (`drafting.py`)
- The model reads evidence only when the group allows AI, the person drafting has AI features on and, for an item
  that belongs to someone, that person has them on too. Everything else becomes a plain dated line (`ai_note`:
  `group_no_ai` | `no_opt_in` | `ai_unavailable`). Budget, pause or provider errors give the plain draft.
- Fixed system prompt; the timeline travels as untrusted data (`agents.api.wrap_untrusted`, `agents.api.ask_llm`).
- A claim is rejected (`rejected_claims`) without a valid ref, or with a number or a person its refs do not show.

## Approval (`service.py`, `people.py`)
- Needed: the paper's authors, everyone whose item a fresh draft holds, everyone the words name (also people who have
  left the group; they see the story and only the cited evidence), and whoever drafted or edited it.
- Every change to the words clears approvals. `approve` and `publish` send the `version` the person read (409 if it
  changed). Anyone needed can decline (with a note) or take their approval back.
- States: draft -> approved -> published -> retracted; draft/approved -> private. `reopen` leaves private and
  retracted; drafts can be deleted by their starter or a group admin.
- Publishing posts a thread through the social bridge (all of it or none). `unpublish`, revoking a cited private item,
  or deleting the account of someone quoted deletes the posts (retried by the worker if the feed refuses).

## Routes (under /v1/makingof; members, agents get 403)
`POST /stories` {group_id, manuscript_id?, subject_id?}, `GET /stories?group_id=`, `GET|DELETE /stories/{id}`,
`GET /stories/{id}/timeline`, `PUT /stories/{id}/claims` {claims, title?, version?},
`POST /stories/{id}/redraft|approve|decline|publish|unpublish|keep-private|reopen`,
`GET /dead-ends` (own, to choose from), `PUT /optins`, `POST /optins/revoke`, `GET /optins`. Drafts and redrafts: 10 a day per member.

## api.py
`timeline_for(db, group_id, requester_id, manuscript_id=None, subject_id=None) -> list[dict]`,
`export_user_data(db, user_id)`, `delete_user_data(db, user_id)`.

Events published: `makingof.published` {story_id, group_id}. Consumed: `user.deleted`, `group.member_left`.
Notifications: `makingof.approval|ready|declined|published|retracted` (data.story_id).

## Not done
Consent from people who were never group members; names in ledger text of people outside the group are not detected;
Paper Room milestones depend on that module publishing `paperroom.*` events with `group_id` (not verified).

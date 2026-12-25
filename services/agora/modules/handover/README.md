# handover: "Unfinished Business"

## 1. Handovers (exit interviews)
A handover starts when a person leaves a group (`group.member_left`), when they start one themselves, or when a group
admin asks them to. Only the person writing it can read their answers, drafts and versions (admins too get 404).

- Six structured questions, one at a time. Half-typed answers are saved on the server; any answer can be skipped or
  changed later.
- **AI is off unless the person allows it for that handover.** It also needs AI switched on in their settings and a
  group that allows AI (`ai_policy` other than `humans_only`), and `agents` running. With AI allowed: at most 3
  follow-up questions and a written draft, sent as confidential material (refused by a hosted provider that is not
  confirmed zero-retention), answers in the message only. Any failure falls back to the next point.
- Without AI the draft is built from the answers: one Markdown section per topic, with topics not covered listed.
- The author reviews and edits the draft (each draft and each round of edits is a version that can be restored), then
  files it. Nothing is filed without that step; filing names the version read, is refused for abusive text or for
  someone banned from the group, and the group sees only the filed text. Later edits stay private until filed again.
- The author (even after leaving) or a group admin can take a filed document back out of the group.
- After leaving a group the author keeps their own notes but cannot read the group's documents or projects.

## 2. Stalled projects
A member lists a project (title, summary, skills, credit offered) after confirming they may offer it. Only matched
people hear of it, unless the lister also puts it on the board, which shows every member an anonymous teaser.

- `match` uses `matching.api.search_people`: 5 new people per press, 5 presses a day, 15 people per listing. Members,
  agents, unreachable and blocked people are left out.
- Before agreement the other side sees only the teaser: skills needed and credit offered.
- The person says they are interested (or offers from the board); the lister or a group admin sends credit terms; the
  person accepts or declines the exact terms shown. The first acceptance takes the listing.
- The agreement is recorded here (`handover_agreements`) and copied to the contribution ledger when `ledger` is on.
  Then the finisher sees title, summary, group and a contact person.
- A block between the person and anyone in the group is never announced: their interest is not shown to the group,
  and terms already sent close the offer when answered.
- Every change to a listing or an offer holds the project row, so two people acting at once take turns.
- The lister or an admin can decline a person, close the listing, or reopen it if an agreement falls through.

## Routes (`/v1/handover`)
- `GET|POST /interviews` ({group_id, person_id?}); `GET|DELETE /interviews/{id}`
- `PUT /interviews/{id}/ai` {use_ai}; `PUT .../saved` {turn, text}; `POST .../answer` {text, turn?};
  `POST .../skip` {turn?}; `PUT .../turns/{n}` {text}
- `POST .../draft`; `PUT .../draft` {text, version?}; `GET .../versions/{v}`; `POST .../versions/{v}/restore`;
  `POST .../decide` {approve, version?} (human only, like every write)
- `GET /groups/{gid}/handovers` (member); `DELETE /groups/{gid}/handovers/{id}` (author or admin)
- `POST|GET /groups/{gid}/stalled`; `POST /stalled/{pid}/match|close|reopen`;
  `POST /stalled/{pid}/matches/{mid}/terms` {terms} / `.../decline`
- `GET /board`; `POST /board/{pid}/offer`; `GET /offers`; `POST /offers/{mid}/interest` {interested};
  `POST /offers/{mid}/accept` {accept, terms_version?}

Listing, matching, offering terms and everything on the finisher's side are 18+.

## api.py
- `start_exit_interview(db, group_id, leaver_id) -> str | None`
- `approved_handovers(db, group_id, viewer_id) -> list[dict]`
- `export_user_data(db, user_id)`, `delete_user_data(db, user_id)`: deletion removes answers, drafts and offers; a
  filed document stays with its group without the author's name, and agreements stay without the person's id.

## Events
Consumes `group.member_left`, `user.deleted`. Publishes only `notify` (kinds handover.interview / ready / offer /
interest / terms / declined / withdrawn / agreed / ended).

## Not done
- No expiry or reminder for unfinished handovers.
- The rights confirmation is the lister's word; nothing checks who owns the data.

# tally: "Has Anyone Tried This?"

Ask a question of every relevant group's private records without posting it publicly, and get a no-names tally back.

## Flow
1. A member asks (question, up to 10 tags, K = how many groups must answer first: 3 to 20, default 3). If the text
   seems to name a paper, a person or a lab they are asked to reword it; they can still send it (`wording_ok`).
2. The worker job `tally.tick` (every minute) sends it to the closest groups, at most 50. Asking itself does no
   matching, so its speed says nothing about how many groups matched.
3. Each group sees it in its private inbox, without anything about the asker. A member can ask the group's AI for a
   draft built from the group's own notes.
4. A human member decides for the group: answer (tried or not; `worked` / `could_not_reproduce` / `mixed`; optional
   note), just be counted, or stay silent. An answer is final, because nothing records which answer came from which
   group. Silence can be changed while the question is open.
5. The asker sees a tally, never live (below). The question ends after 30 days, or when the asker closes it; the asker
   can delete it at any time, or replace it with a new wording (`replaces`), which deletes the old one and its answers.

## Who is asked
Groups are compared by a cached vector (`tally_group_index`) of their name, description and topics, or of the topics
set here alone (`topics_only`). Only changed groups are embedded again. New questions wait while groups are missing from
the index. Never asked: groups that opted out, are closed, are younger than 7 days (`AGORA_TALLY_MIN_GROUP_AGE_DAYS`) or
hold 25 undecided questions; interviews, post discussions, AI rooms and data conversations; any group the asker made, is
in or was ever in; groups with a member who blocked the asker or was blocked by them; groups that mix younger and adult
members with respect to the asker.

Notification: only the group's admins, and each person at most once a day over all their groups.

## What the asker can learn
- Never which groups, or how many, were asked. A question nobody was asked looks exactly like one that waits.
- The tally is a stored snapshot. It is made or replaced only at UTC midnight (first look at least 12 hours after
  asking) and only when at least K groups have answered since the last one. Closing early does not bring it forward.
- Answers left over when a question ends (fewer than K) are deleted unseen.
- The number of groups that answered is part of a shown tally; the number that stayed silent is not.
- Notes are shown word for word, sorted by text, together with at least K new answers. A note with a link, e-mail
  address, phone number or handle is refused; a note that has the group's name, a member's name, a paper or a person in
  it needs a confirmation.
- An answer from a group the asker has joined is left out of the tally. The group is not told, because that would name
  the asker; the screen says it in general terms.
- One person counts once per question, however many groups they are in.

## What is stored
Answers have no group, person or time, and are deleted when the question ends (the snapshot stays). An inbox row says
that a group decided, not what or when; rows go 30 days after the question ended, undecided ones at once. "One person
counts once" uses a keyed hash per question, deleted when the question ends. Members see dates, not times.

Inbox: members see questions that arrived since they joined; the asker never sees their own question in a group's inbox.
AI members read the inbox and the notes AI may read, only while the group lets AI read, and never decide.

Notes: each note has `ai_ok` (may the group's AI read it; chosen by the writer, default follows the group's AI setting).
Its writer can edit it, its writer or a group admin can delete it. At most 500 per group. Drafts use
`agents.api.ask_llm(confidential=True)`; question and notes are untrusted messages. When there is no draft the reason is
returned (`draft_state`: `no_notes`, `ai_off`, `limit`, `unavailable`). A draft is removed once the group decides.

## Routes (`/v1/tally`)
- `POST /questions` {text, tags, k, wording_ok, replaces}; `POST /questions/check-wording` {text}
- `GET /questions` (mine, `limit`/`offset`); `GET /questions/{id}`; `POST /questions/{id}/close`; `DELETE /questions/{id}`
  (asker only, else 404). `state`: `waiting`, `released`, `closing`, `closed`, `no_tally`.
- `GET /groups` my groups that can be asked, with how many questions wait
- `GET /groups/{gid}/inbox` (member, `limit`/`offset`)
- `POST /inbox/{delivery_id}/draft`, `/check-wording` {text}, `/respond` {choice, tried, outcome, note, wording_ok},
  `/report` {reason, details} (human member). A report goes to the moderators, who can see who asked.
- `GET|PUT /groups/{gid}/settings` {opted_out, topics, topics_only} (read: member; change: group admin)
- `GET|POST /groups/{gid}/notes`, `PUT|DELETE /notes/{id}`

Limits: 5 questions per member per day (withdrawing does not give one back). Questions, tags and answer notes pass
`moderation.api.check_text`.

## api.py
- `ask_question(db, asker_id, text, tags=None, k=3, wording_ok=False) -> str`
- `tally_for(db, question_id, asker_id) -> dict`
- `tick(db, now=None)` (job), `purge_expired(db, now=None)` (job, hourly, also while the module is off: ends questions
  that are over and deletes their raw answers), `export_user_data`, `delete_user_data`

## Events
Publishes `notify`: `tally.question` (group admins), `tally.released`, `tally.ended` (asker). Consumes `user.deleted`
(questions with their answers, and notes, are deleted), `user.banned` (open questions end), `group.archived`,
`group.member_left` (last human member: everything of the group is deleted), `group.ai_policy_changed` (drafts removed).

## Files
`rules.py` numbers and shared checks, `service.py` the asker, `routing.py` who is asked, `inbox.py` the answering side,
`releases.py` tallies and the job, `notes.py` notes and settings, `wording.py`, `lifecycle.py`.

## Good to know
- K counts people and groups, not independence: it cannot tell colleagues from strangers.
- The wording check is a set of patterns: it misses names and flags some harmless words.
- Notes are typed in by members; files in a group's workspace never pass through Agora.

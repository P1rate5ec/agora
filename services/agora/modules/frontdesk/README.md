# frontdesk (The Front Desk)

One public desk per paper, run by its author with the notes the paper left out. Anyone can ask. By default the author
answers; an author may let an AI answer from their quotable notes. An answer can be published on the page and kept as a note.

Files: `service.py` desks, settings, helpers; `notes.py`; `asking.py` the reader's side; `answering.py` the AI; `queue.py`
the author's side; `staffside.py` reports, moderators, outcomes.

## How it works
- **Open** `POST /v1/frontdesk/desks {identifier, ai_answers=false}`. Authorship is proven by a DOI among the member's works
  that is NOT `unverified` (tied to their signed-in ORCID iD), or their ORCID iD among the paper's authors. Otherwise the desk
  is `pending_verification` (no page, no questions) until a moderator verifies it. A proven author replaces an unproven claim
  (`superseded`; the claimant keeps their notes, the author never sees them). Calling it again re-checks a pending desk.
- **Notes** are private by default. A private note is seen by the desk's staff only. No reader-facing path loads, ranks,
  counts or compares against private notes, so answers, status, messages, citations and model calls are the same with and
  without them (tests/frontdesk/test_private_notes.py).
- **Ask** `POST /public/{slug}/ask` (visitors get an `asker_token`) or `POST /desks/{id}/ask`. The question is stored as waiting
  and committed before any model call: a slow or failing model cannot lose it. With AI on, the model sees the abstract and
  quotable notes, must state its confidence and cite; anything else goes to the author. The reply carries `similar` published answers.
- **People-only mode** (the default, and whenever `agents` is off or production has no model key): every question goes to
  the author, no model call. `ai_answers` in the page says which mode a reader is in. A question asked under "no AI
  answers here" is never sent to a model, not for a draft and not after the switch is turned on (`ai_ok`; `no_ai` in the ask).
- **Approval**: with AI on, the first `approve_first` (0-50, default 5) confident answers wait as drafts
  (`escalation_reason="needs_approval"`); `POST .../approve` sends one as it stands. After that many the AI answers directly.
- **Drafts on request** `POST .../questions/{qid}/draft`: staff ask the AI to draft from all notes (409 when AI is off here or for this question). Private notes are sent as
  `confidential` (refused unless the operator confirmed a zero-retention provider; then only quotable notes are used).
  `repeats_private_note` warns about word-for-word overlap. Only a person sends it.
- **Answer** `.../answer {text, save_as_note, note_title, quotable, publish, replace, from_draft}`; `replace` corrects an earlier answer, the
  AI's too. `.../publish`, `.../save-note`, `.../dismiss`, `.../ignore-asker` (no more questions from this member, without
  learning who), `.../report` (moderators get the text and the account). States: escalated, answered, resolved, dismissed, hidden.
- **Labels**: "AI answer...", "Written by AI..., checked by the author.", "Written with AI help, approved by the author.",
  "Answered by the author". `provenance.py` compares the text with the AI's own, so a copied draft is labelled too. Marks like
  [N1] are shown only next to the citation they stand for. Staff never see who asked.
- **Helpers** `POST/DELETE /desks/{id}/staff`, `POST .../staff/accept`: invited, see nothing but the paper until they accept, and may leave.
  A block in either direction ends their access.
- **Settings** `PATCH /desks/{id}`: away, away_message, digest (instant|daily), ai_answers, approve_first, allow_anonymous. `DELETE` closes the desk.
- **Readers** `GET /asked` (mine, on all desks), `GET|POST /public/{slug}/questions/{qid}[/check]`, `POST .../withdraw`, `POST /public/{slug}/report`.
- **Others for staff of the desk** `GET /desks/mine`, `/desks/{id}`, `/questions?status=&limit=&offset=`, `/questions/{qid}`, `/stats`, `POST /preview`, `/digest/send`.
- **Moderators** `GET /staff/desks`, `/staff/questions`, `/staff/outcomes` (counts only); `POST /desks/{id}/verify|takedown|restore`,
  `/questions/{qid}/hide`. Not for a desk they run.

## Limits and privacy
Signed-in 20 questions/h; visitors 8/h per address and 40/h per desk; 200/h per desk; 150 AI tries/day per desk; 60 drafts/h; 20 new
desks, 20 invitations and 20 reports a day. An address is only a rate-limit key: keyed, changed daily, IPv6 by /64, purged with
the rate-limit rows, never stored with a question. Blocks, the younger-member rule and "ignored" give a reader one same answer. A desk
whose owner is banned, deactivated or deleted has no page. The page is cached for 60 s, everything else is `no-store`.
Alerts name the paper, never the question.

## Events, jobs, api.py
Notifies `frontdesk.question`, `.answer`, `.helper`, `.desk`. Job `frontdesk.send_due_digests` (hourly): daily digests, and
questions no alert announced (at most 6 instant alerts an hour per desk). Consumes `user.deleted`.
`desk_for_paper(db, identifier) -> dict | None`, `export_user_data`, `delete_user_data` (questions a member asked are deleted;
published ones stay without a link to them). Setting: `AGORA_FRONTDESK_MIN_SIM` (default 0.18, above the model's floor for unrelated texts).

## Not built
A voice interview of the author. Visitors without an account cannot be notified (they check back in the same browser).
Answer quality and MIN_SIM are untested with a real model.

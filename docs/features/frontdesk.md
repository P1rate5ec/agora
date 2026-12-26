# Front Desk

Module `frontdesk`. Web screens: `/front-desk`, `/desk/{slug}`. How to switch features on and watch them: [README](README.md).

## What members get

A paper's author opens a public page where anyone can ask about the paper, and answers from the notes the paper left out. The author may let AI draft or answer from notes marked quotable.

## Who can use it

Members who proved authorship open desks (others wait for a moderator); signed-out visitors can ask. While labs, alpha or beta, signed-out pages answer 404 until the module is `ga`.

## Settings and keys

- Channel: `AGORA_FEATURE_FRONTDESK` or `frontdesk` in `release_manifest.json`
- `AGORA_ANTHROPIC_API_KEY` for AI answers (without it, or with `agents` off, every question goes to the author)
- `AGORA_FRONTDESK_MIN_SIM` (optional)

## What must be on first

- Nothing is required. A moderator for unproven desks and reports.

## What starts running

- Worker jobs: `frontdesk.send_due_digests` (every hour)
- An hourly job sends daily digests and alerts not yet announced.

## What to watch

- Staff tab "Desks" on /feature-queues; `GET /v1/frontdesk/staff/outcomes` (counts)
- Log lines `front desk draft failed`, `front desk model call failed`
- Worker log `job frontdesk.send_due_digests failed`

## Member questions

**Why is my desk "pending verification"?**
Agora could not tie you to the paper through your ORCID iD. A moderator will check.

**Was this answered by AI?**
Every answer is labelled: AI answer, checked by the author, AI help, or answered by the author.

**Can readers see my private notes?**
No. Readers, searches and the AI's answers to readers never use private notes.

**I asked without an account. How do I see the reply?**
Come back to the same page in the same browser.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `frontdesk.send_due_digests`.

## Export and deletion

- Export holds desks, notes and questions. Account deletion deletes questions a member asked; published ones stay without a link; a deleted author's desk has no page.
- The member's data download includes this feature's records even while it is off.

## Limits

- 20 questions an hour signed in, 8 an hour per address for visitors, 200 an hour per desk, 20 helpers. Answer quality is untested with a real model.

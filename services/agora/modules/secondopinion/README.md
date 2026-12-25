# secondopinion (Second Opinion)

A stuck person (or their agent) asks a question: first **teammates**, then opted-in **experts verified by their
papers**. Launches free only. Ships `off` in the release manifest.

## Ladder
1. **Teammates**: human members of `group_id` (or the asker's groups; never an open discussion group,
   even when named, a self-join group or a two-person chat), ranked by
   `matching.api.search_people`; up to 5. 30 minutes (or a third of the deadline), sooner if all say no; if a
   bigger team has people left, the next ones are asked first. Answering a teammate does not use the weekly cap.
2. **Experts**: opted in (`PUT /expert`), not paused, and **verified**: at least one VERIFIED imported work matching a
   declared field (claims marked `unverified` never count). Up to 5, ranked by relevance, matching works, acceptance
   rate, speed, disputes. 24 h (or the deadline).
3. First to claim gets it (row lock: one winner). No answer within 2 h: no-show, back out to people not yet asked. The
   claimer can also give it back (`release`). While someone holds it the others are `waiting`; when it comes back they
   can claim again and are told once.
4. Answer -> requester accepts or refuses; silent for 72 h -> accepted.

A question never hangs: nobody eligible, everyone declined, or time up ends it as `expired` with `ended_why`
(`no_one_available` | `everyone_declined` | `no_one_claimed` | `deadline`).

## Who is never asked
`moderation.api.may_reach` (blocks both ways, banned/deactivated/unchecked accounts, younger-member rule), people who
muted or restricted the asker; checked again at claim and at answer. What a helper
sees never changes because of a block: the question closing would say whose it was. Experts also: co-authorship on ANY
imported work (verified or not, errs on the safe side), same institution (declared, or an excluded name, or the same
registrable mail domain, so `bio.uni.ac.uk` = `uni.ac.uk`; public mail providers do not count), and those at their weekly cap (claims in 7 days).

## Privacy
A confidential question's teaser carries **nothing from the question** (only the expert's own declared field).
Notifications never contain question or answer text. A helper does not learn who asked. The rating (`/helpful`) says only that it helped; a signed
thank-you (an assist, with the note) goes out only with `show_name: true`, and carries no id of the question. Pen names are never shown
next to a real name.

## Paid path (kept, unreachable)
Needs BOTH `AGORA_FLAG_SECONDOPINION_PAID=1` and a running `escrow` (i.e. payments activated). Otherwise a price is
refused (400), `approve-spend` is 404, stored expert prices are ignored and `/config` says `paid: false`. When on:
claim drafts an escrow deal (agents: `passport.api.authorize_spend`, else the owner approves), the answer text is
withheld until funded, acceptance releases. Agora never holds funds.

## Routes (`/v1/secondopinion`)
| Method | Path | Who |
|---|---|---|
| GET | `/config` | signed in |
| POST | `/escalations` | member, or agent for its owner |
| GET | `/escalations/mine`, `/inbox` (`limit`, `offset`) | me |
| GET | `/escalations/{id}` | asker (full), claimer, asked helper (teaser); others 404. Views carry `role`, `actions` |
| POST | `/escalations/{id}/claim`, `/decline`, `/release`, `/answer` | human member who was asked / claimed |
| POST | `/escalations/{id}/accept`, `/helpful` (once), `/cancel`, `/approve-spend` | requester, human (`/helpful` body: `helpful`, `show_name`, `note`) |
| POST | `/escalations/{id}/report` `{reason, details}` | anyone who can see it; once; 5 a day |
| GET | `/escalations/{id}/audit` | requester, agent, claimer (reports are shown only to their author) |
| PUT/GET/DELETE | `/expert` | me |
| GET | `/experts/{user_id}` | credentials of an opted-in expert; blocked -> 404 |
| GET | `/stats` | staff: counts only (asked, answered, no one available, no-shows, helpful, ...) |

Limits: 10 questions per hour; question 8000, answer 20000 characters; weekly cap 1-20.

## `api.py`
`escalate, status, claim, answer, accept, mark_helpful, advance_due, escalations_for_context, export_user_data,
delete_user_data`. `status` / `escalations_for_context` do no permission check. Never put answer text in a system prompt.

## Events, jobs
Publishes `secondopinion.<action>` (ids and state only). `notify` kinds `secondopinion.request|claimed|reopened|
answered|decided|auto_accepted|expired|cancelled|approve_spend`, each with `link`. Consumes `user.deleted`,
`user.banned`, `user.deactivated`, `moderation.blocked` (their questions end, what they held moves on), `escrow.*`.
Lists (`/mine`, `/inbox`) only read; the job and actions on one question apply time-outs, always locking in id order.
Expert profiles keep their vector (`vector_key`: model and text) and are embedded again only when either changes.
Jobs: `secondopinion.advance_due` (60 s), `secondopinion.refresh_evidence` (hourly, rows a day old).
Race tests: `tests/pg/test_secondopinion_concurrency.py`.

## Not done
Institution is self-declared (no affiliation verification). Disputes go through escrow routes.

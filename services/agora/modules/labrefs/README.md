# labrefs: Two-Way References

Before joining a lab, a member privately asks people who provably worked there. Everybody speaks under a one-off
name. Private conversations only. **No public ratings, no totals about a lab, ever.**

**Switches (both OFF).** `AGORA_FLAG_LABREFS=1` turns the feature on; off, every route answers 404
`{"detail": "feature not enabled"}` and the job does nothing. `AGORA_LABREFS_FREE_TEXT=1` additionally allows written
messages; without it only the ready-made questions exist. Both wait for legal review.

## How it works
1. **A lab** is one page per lab head (ORCID iD, check digit verified, never returned by any route). Adding a lab that
   exists returns the existing page.
2. **"I worked there"** (`evidence.py`) is checked by Agora: `coauthorship` (a verified import whose published author
   list names both iDs) or `orcid_employment` (a job record an *organisation* put in the member's ORCID record, naming
   the institution and the lab; not for a lab whose name any other could have, like "Department of Chemistry"). What a member merely claims never counts, nor does an institution's e-mail address.
   One refusal text for every reason. Checked again monthly. Former members can be asked unless they switch it off;
   current members only if they switch it on.
3. **Asking**: not for people connected to the lab, accounts under 7 days, or twice within 90 days. The asker ticks that
   they read how it works.
4. **Being asked**: up to 12 random willing people get the question in their inbox with what Agora could check about
   the asker (ORCID sign-in, same institution). They answer or decline; nobody hears about a no.
5. **Answering**: five ready-made questions, any may be left out, changeable until passed on. Then, if switched on,
   written messages. A conversation ends 14 days after the asker first sees it, or when either side ends it; the person
   who answered can also take everything back.

## Routes (`/v1/labrefs`, people only; AI agents get 403 everywhere)
`GET|POST /labs` · `GET /labs/{id}` · `GET /labs/{id}/availability` · `POST /labs/{id}/affiliations` ·
`GET /affiliations/me` · `PATCH|DELETE /affiliations/{id}` · `GET|POST /inquiries` · `GET /inquiries/{id}` ·
`POST /inquiries/{id}/close` · `GET /inbox` · `POST /invites/{id}/respond` · `GET /threads` · `GET /threads/{id}` ·
`POST /threads/{id}/answers|messages|end|report`.
Staff: `GET /admin/threads` (reported only) · `GET /admin/threads/{id}?reason=` · `POST /admin/threads/{id}/close`
`{reason, bar?}` · `POST /admin/labs/{id}/hide` · `GET /admin/outcomes` (counts, small ones blurred).

## api.py, job, events
- `flag_enabled()`, `orcid_provider() -> "real"|"fake"`, `verified_labs_of(db, user_id)` (for that member only),
  `export_user_data`, `delete_user_data`.
- Job `labrefs.erase`, hourly, also while the feature is off: closes what members left and deletes old conversations.
- Job `labrefs.tick`, hourly (`cleanup.py`): passes on what is due, closes what members left, checks evidence again, publishes the weekly yes/no,
  forgets conversations 30 days after they end (reported ones after 180) and inquiries after 90. While the feature is off it
  only closes and forgets. Readers apply both rules themselves (`conversations.kept`), so a late job never shows more.
- Publishes `labrefs.inquiry_opened {}`. Consumes `user.deleted`. One notification kind, `labrefs.update`.

## ORCID (`orcid.py`)
`GET https://pub.orcid.org/v3.0/{iD}/employments`, no key. Real with `AGORA_INTEGRATIONS_LIVE=1` (the same switch as
research imports), otherwise a stand-in that finds nothing. Tests use a mock transport.

## Threat model
| Attack | Answer |
| --- | --- |
| Few former members | At least 3 different people (by ORCID iD, so several accounts are one person) or nobody is asked |
| Watching the pool | One yes/no per lab, recomputed weekly for everyone. Never a count, never live. If too few are left when somebody asks, nobody is asked and the asker sees an inquiry without answers |
| Blocking people one by one, before or during | The asker's blocks change nothing at all: not who is asked, not what is passed on. Who has blocked the asker is not asked. Once somebody was asked, no block by either side changes anything, and the pages say so: to stop, end the conversation |
| Order of messages | For the asker, a message stands where it was passed on, not where it was written |
| When it happened | A yes is passed on at noon UTC 12 to 60 hours later; answers and messages in four daily rounds. The other side sees days, not times |
| Linking to a known pen name or to an earlier answer | A fresh random name in every conversation; no badges |
| Lock screens | One neutral text for both sides, no lab, no role |
| The lab head asks | Refused when recognisable (iD, claim, joint paper); otherwise the 7 days, the 90 days, the "same institution" note and a warning before answering |
| Leaving | Ending, taking back and deleting the account take effect for the member at once; the asker sees it at noon UTC 12 to 60 hours later. Taking back and deleting look the same |
| A ban in the middle | Nothing more is passed on; nobody is told |
| Staff | See reported conversations only, by side, with a recorded reason, never who. "Bar this side" works without showing who it is |
| Retaliation by report | The queue entry has no reporter and names only the side |

**Not solved, and said to members before they start:** what somebody writes or how; an asker who knows everybody
and guesses; an asker who notices that a profile vanished in the days before a conversation closed; somebody asking on the head's behalf; an operator with database access; a court order.

# outsideear: Outside Ear

Private advice from a senior researcher with no detectable ties to your supervisor or institution. Neither side learns
who the other is unless both choose to. **Personal peer advice, not legal, medical, HR or union counsel**: `GET
/resources`, every question and every conversation carry `framing` and `crisis` texts. The crisis text names no phone
number by default; the operator adds reviewed, region-specific resources with `AGORA_OUTSIDEEAR_CRISIS_TEXT`.
Release channel `off` (`core/release_manifest.py`). People only: AI agents can neither read nor write here, and no
text from this module goes to a language model.

## Flow
1. **Advisers volunteer**: topics, a monthly capacity (1-20), an enabled pen name and a senior career stage.
   Seniority (`advisers.seniority`) is `career` (Agora staff checked it), `record` (ten or more OpenAlex works on a
   verified identity, the first at least ten years ago) or `self` (only their word). `self` advisers are shown as "not
   checked by Agora" and are asked only when the requester allows it (`verified_only=false`).
2. **Someone asks**: the situation, topics, people to keep out (members picked by name in `named_people`; names,
   emails, ORCID iDs or institution web addresses in `named_parties`). No route returns who they keep out. The adviser
   sees a one-time name ("Blue Cedar 42") that belongs to this conversation only; `use_pen_name=true` shows the asker's
   Agora pen name instead. Three questions in any seven days, `again` included.
3. **Matching** (`service.eligible_advisers`): advisers with capacity left, ranked by `matching.api.search_people` and
   topic overlap, minus everyone tied to the requester, to a person they keep out, or to a person they blocked. This is
   the only place where the two people are looked at together: a block made later changes no answer of any route.
   Three advisers hold the question at a time, nine at most over ten days; each has three days. A pass or silence moves
   it on. An adviser holds at most three waiting questions.
4. **Delivery is random and batched** (`timing.py`): 20 minutes to 4 hours after asking, on quarter hours.
5. **Offers** show topics, the situation and a last day to answer. The first to accept gets the conversation (a
   compare-and-set on the offer and the question, and a unique index on `request_id`); for everyone else the offer is
   then a plain 404. The requester sees `matching`, `matched`, `no_match` (after the ten days) or `closed`, and never how
   many people were asked or passed.
6. **Conversation**: 30 days, encrypted at rest, own participant ids, dates without a time of day. The asker sees the
   acceptance, and each side the other's messages, 2 to 35 minutes later (`timing.shown_at`), so reloading the page does
   not show when the other person is there. Your own message says `on_its_way` until then. It is not on the chat
   servers, where the accounts would see each other.
7. **It ends** when either side closes it, after 30 days, or with an account. All look the same to the other side: the
   text is gone from both screens at once, and the adviser no longer sees the topics. After an account is suspended or paused, the end comes 1 to 24 hours later.
   `close` with `avoid=true` never matches the two again (a keyed fingerprint of the pair, kept a year).
8. **Thank-you** (requester): a private note. For the adviser's profile, the requester confirms that this shows who they
   are, then the adviser confirms the same, and only then `assists.api.give(..., context_kind="other")` creates a signed
   thank-you that does not mention Outside Ear. A refusal is not reported back. When Assists is off, the note stays.
9. **Reports**: see below.

## Routes (`/v1/outsideear`)
| Route | Notes |
|---|---|
| `GET /resources` | texts, topics, what is and is not checked, limits |
| `PUT /adviser`, `GET /adviser/me`, `DELETE /adviser` | `{topics, monthly_capacity, active}`; the view has `verified` and `basis` |
| `POST /requests`, `GET /requests`, `GET /requests/{id}` | `{situation, topics, named_parties, named_people, verified_only, use_pen_name}` |
| `POST /requests/{id}/close`, `POST /requests/{id}/again` | `again`: same question, nobody who saw it before |
| `GET /offers`, `POST /offers/{id}/respond` | `{accept}` |
| `GET /conversations`, `GET /conversations/{id}` | |
| `POST /conversations/{id}/messages` | `{body}` |
| `POST /conversations/{id}/close` | `{avoid}` |
| `POST /conversations/{id}/report` | `{reason, note, include_messages, close}` |
| `POST /conversations/{id}/thanks` | `{text, count_on_profile, reveal_identity_ack}` |
| `POST /conversations/{id}/thanks/profile` | adviser: `{accept, reveal_identity_ack}` |
| `GET /admin/reports?status=`, `POST /admin/reports/{id}/open`, `.../resolve`, `.../identity` | staff; `identity` admins only |

Anything missing, taken, withdrawn, expired or someone else's answers `404 {"detail": "not found"}`.

## Reports and staff
Only the two sides can report. The report names a side ("adviser", "requester"), not an account; the account id, the
note and any attached messages are encrypted. Staff open a report with a reason (written to the staff log) and read note
and messages by role. `resolve {action: "remove"}` takes the person out of Outside Ear without showing who it is;
`dismiss` later undoes that. Only an admin can open the identity, with a reason. Staff who were
part of the conversation, on either side, get a 409 on all three (`crypto.person_tags`: a fingerprint, not an id). The general moderation queue gets a
system report without the reporter or anyone's words; it names the account only when an adviser is reported.

## Jobs
`outsideear.tick` (5 min: deliveries, notices, offer expiry, delayed ends), `outsideear.keep_looking` (hourly),
`outsideear.rotate_keys` (daily), `outsideear.purge_expired` (daily, registered in `agora.jobs`).

## What is kept, and for how long
| What | Erased |
|---|---|
| Messages | at expiry; else at most 7 days after closing (so a late report can attach them) |
| Question, people kept out, offers, conversation, thank-you note, notices | 7 days after the end |
| Reports | 30 days after they are resolved, 180 days at most |
| "Never match us again" fingerprints | 1 year |
| Everything of a deleted account | at once |

Export (`export_user_data`): the member's own settings, questions with the people they keep out, own messages and thanks.
It never says who the other side is.

## Keys
`AGORA_OUTSIDEEAR_KEY` holds one or more Fernet keys separated by commas, newest first. The first writes, all read; every
stored text names the version of its key. To rotate: put a new key in front, wait until `outsideear.rotate_keys` returns
0, remove the old key. "Never match us again" fingerprints cannot be re-made, so those older than the removed key stop
working; keep the old key for a year to avoid that. Production without a valid key answers 503 and stores nothing.
Elsewhere the key is derived from an app secret. With a lost key, screens and exports show "(This text can no longer be
read.)" and erasure still works.

## api.py
`is_tied(db, a, b)` · `purge_expired(db) -> int` · `export_user_data(db, user_id)` · `delete_user_data(db, user_id)`

## Events
Publishes none. Consumes `user.deleted`, `user.banned`, `user.deactivated` (also while the module is off). One notice
kind for both sides and every event: `outsideear.update`, "You have a private update", with empty body and data, sent
after a random delay, and once until the person opens the conversation.

## What it cannot promise
- **What people write.** Up to nine advisers read the question, and nothing on the server removes a telling detail. The
  web app points out names, places, dates and contacts before sending; it cannot judge a story that only fits one person.
- **Ties nobody recorded**: friendships, committees, past jobs, colleagues with a personal email address, works nobody
  imported. The app lists this next to what is checked.
- **Operators.** Encryption at rest protects a stolen database copy, not text from someone who holds the key and the
  database. It is not end-to-end encryption, and the app says so.
- **Pen names** are the same across Agora; that is why the asker's is off by default. Advisers show theirs.
- **Someone with several checked adviser accounts** can see that one is offered a question and another is not, and guess
  that the asker is tied to, blocked or named the second.
- **A thank-you note goes with the asker's account**: if they delete it within the week after closing, the adviser sees
  the note disappear. An adviser's own pen name (or an asker's, if they chose to show it) then reads "Former member".
- **Emergencies.** Agora cannot step in; the texts point to local emergency services.

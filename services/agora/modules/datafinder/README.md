# datafinder: "Who Has This Data?"

A no-names search across groups' private data catalogues. Descriptors only; no data is uploaded. Ships `off`.

1. A group member adds a **data card**: kind of data, organism/material, size bucket, details (`conditions`), access
   terms, rights holder. Details are neither shown nor matched in searches unless `share_conditions` is on.
2. A member searches and gets coarse descriptors with opaque per-search refs; never a group, card id or score.
3. `request` on a ref (within 7 days) reaches the group's admins and the card's author. They see the message and at
   most three research fields, **not who is asking**. Asking is the searcher's agreement to be named if the group agrees.
4. An admin or the card's author (human) decides. Yes: both sides are named at once and a private conversation group
   (`datafinder_conversation`) opens with the decider and the searcher. No: the searcher sees only "declined".
5. Optional, only while `escrow` runs: the group proposes a draft deal (`purpose=dataset`); else "deals are switched off".

## Against probing
Humans only; 10 searches and 10 requests a day; at most 10 results a search and 30 different datasets shown to one
person in 7 days; filters match whole words; order carries no score; own, archived and empty groups are
hidden. **Blocks do not change results** (a dataset that disappears would name its group). A repeat request for the same
dataset, more than 3 waiting to one group, or a block either way looks normal to the searcher (waiting, then "no answer"
after 30 days) but is never delivered. Asking again after a withdrawal replaces the old request; the group is notified at
most once in 90 days. Remaining limit: a rare organism or method
named on a card can still point to a lab; the card form says so.

## Routes (`/v1/datafinder`, human members)
| Method | Path | Who |
|---|---|---|
| GET | `/config` | signed in: `deals`, `searches_per_day`, `answer_days` |
| POST/GET | `/groups/{gid}/cards` | group member (others 403) |
| DELETE | `/cards/{id}` | admin or author (others: 404 outside the group, 403 inside) |
| POST | `/search` `{text, modality?, organism?}` | member |
| POST | `/hits/{ref}/request` `{message}` | the searcher who got the ref |
| GET | `/requests` | my requests |
| POST | `/requests/{id}/withdraw` | the searcher |
| GET | `/groups/{gid}/requests` | group member |
| POST | `/requests/{id}/decide` `{reveal}` | admin or card author |
| POST | `/requests/{id}/deal` | same, adult |
| GET | `/stats` | staff: counts only |

A group's yes to a request that may no longer be delivered answers 200 with `closed`: nobody is named.
Request states: `pending | revealed | declined | withdrawn | expired (30 days) | closed`.

## `api.py`
`search_datasets(db, searcher_id, text, modality=None, organism=None)` (humans only), `export_user_data`,
`delete_user_data`.

## Events, jobs
`notify` kinds `datafinder.request|revealed|declined` with `link`. Consumes `user.deleted` (searches, results and
requests removed; cards stay the group's without the author's name), `user.banned`/`user.deactivated` (waiting
requests close), `moderation.blocked` (waiting requests between the two close), `group.member_left` (an emptied group's cards retire), `group.archived`.
Job: `datafinder.expire_and_purge` (daily: unanswered requests expire; all search text and refs older
than 30 days dropped, in batches until none is left; card vectors made by another embedding model are renewed).
A search reads a fixed number of queries whatever the catalogue size (closest 300 cards).
Race tests: `tests/pg/test_secondopinion_concurrency.py`.

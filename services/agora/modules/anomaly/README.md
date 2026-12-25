# anomaly: the Anomaly Drawer

A member privately logs a result they cannot explain. If someone independent logs the same one, both are told only that
a similar result exists, and each is asked whether to be introduced.

## Files
| File | What it holds |
| --- | --- |
| `service.py` | entries: log, read, change, delete, limits, what the owner sees |
| `matches.py` | the daily job, who may be introduced, the two steps, ending, reporting |
| `normalise.py`, `data/vocab.json` | words and numbers out of plain text (units, synonyms, word endings, "not") |
| `signature.py` | the structured summary two entries are compared by, and its scrambled form |
| `compare.py` | the two gates and all thresholds |
| `evaluate.py` | measures the matcher on labelled pairs |

The web app has the same `normalise` and `signature` steps in `web/src/lib/anomaly/`. Both are tested against
`services/tests/anomaly/fixtures/signatures.json`. Change them together, and raise `signature.VERSION` (and
`SIGNATURE_VERSION` in the web app) when codes made earlier can no longer be compared: such entries then show "Needs saving again".

## An entry
Required: `system` (what was studied), `method`, `quantity` (what was measured), `direction`, `expected`, `observed`. Optional:
`other_names`, `conditions`, `magnitude`, `label`, `free_text` (private notes, never compared), `group_id`.
Directions: up, down, appeared, missing, flat, shifted, unstable, other.

An entry is read by its author and, if shared, by the members of that group (never the private notes). Entries too general to compare are refused.

**Two modes**
- `server`: the words are stored and compared here.
- `hash_only` ("Keep my words on this device"): the browser sends a code for each specific word, not the sentences. This
  hides the text from someone reading the database. It does **not** stop someone with the database from finding single
  words by trying a dictionary, because the codes must be equal for equal words. The label, direction, size, numbers, dates
  and who logged it stay readable. The member downloads the only readable copy; its fingerprint contains a random part.

A fingerprint (SHA-256) of each entry is sealed through `seal.api` when that module is on; without it the entry has only
Agora's own date. Deleting empties the entry; the seal, a bare fingerprint, stays.

## How two entries are compared
1. **The facts.** The same thing was studied and measured, and the direction agrees. Opposite directions never match.
   Contradicting names (LiFePO4 / LiCoO2), swapped roles, contrasts (knockout / wild type), temperatures, other numbers
   and sizes more than 5 times apart also refuse. Conductance up counts as resistance down.
2. **The story.** What was seen shares enough specific words. If both members switched on "compare the meaning" and the server
   runs a language model with a measured threshold (`compare.MEANING_MIN`), closeness in meaning can pass this gate instead.
   The built-in word hashing is never used for it, and neither is a model without a measured threshold.

`Result` holds the score of each part and the reason for a refusal. Members see which parts agree, never the score.

`AGORA_ANOMALY_THRESHOLD` replaces the threshold of a real model. No paid model is used.

### Measured quality
`python -m agora.modules.anomaly.evaluate tests/anomaly/fixtures/<file> --split <dev|unseen>`, words only:

| Set | Pairs | Should match | Hard near misses | Precision | Recall |
| --- | --- | --- | --- | --- | --- |
| `pairs.json`, used for tuning | 2018 | 82 | 283 | 0.98 (50 of 51) | 0.61 (50 of 82) |
| `pairs_unseen.json`, not used for tuning | 76 | 12 | 36 | **0.71 (5 of 7)** | **0.42 (5 of 12)** |

Read the second row as the estimate, and as a rough one: seven proposals are few.
- Both wrong ones there are the same swap ("naming time" against "naming errors" across two tasks).
- `pairs.json` contains five earlier sets. Each was unseen when first measured and was then added to the tuning set. Over
  all six first looks, with the matcher as it was each time, 28 of 39 proposals were right (0.72).
- No unrelated pair in the unseen set matched. The errors come from near misses written to be hard, which are far more
  common in these sets than among real entries.
- All examples are invented, in English, by the author of the matcher. Real entries have not been tried.
- More than half of the true pairs are missed. The matcher depends on its word lists, and "other names" helps it.
- The language model threshold (0.93 for `nomic-embed-text-v1.5` at 256 numbers) was chosen on all the sets, so it has no
  held-out figure. At 0.93 it adds few matches.

A wrong proposal shows neither person anything about the other's entry.

## Against probing
Someone could log a guess to learn whether others saw the same. What limits that:
- Logging never says whether anything matched. The first comparison is a random 3 to 7 days later, in the daily job.
- 5 new or rewritten entries a day and 40 a month (deleted ones count). Accounts under 14 days are not matched.
- After a match, neither person gets another for 7 days. Three matches in 90 days without a yes pause new ones.
- Two people are proposed to each other once, whatever came of it.
- A match shows no content, name or score of the other side.

What remains: a match itself says that a similar entry exists, and which parts agree. That is what the feature is for.

## Who can be matched
Different people who may contact each other (blocks and bans), share no group, are not connected or asked to connect, and
have no common co-author. A check that cannot run stops the proposal. These are checked again when both said yes. Before
names are shown, blocks and bans are checked once more.

## The two steps
1. Both say yes: each sees the other's pen name, badges and the day their entry was logged.
2. Both choose "Share my name": each sees the other's name and profile, and a connect request is sent.

Whoever changed or deleted their own entry sees the match as ended. A no, a block, a deleted or changed entry looks the same to the other side as no answer yet: the match stays open until it
runs out after 60 days. After step 1 either side can end or report the match. Rewriting or deleting an entry, or switching off
comparing, ends its matches unless names were already shared.

## Routes (under /v1/anomaly, for people only, not agents)
| Route | |
| --- | --- |
| `GET /options`, `GET /vocabulary` | what the form offers; the word lists for the browser |
| `POST /entries`, `GET /entries`, `GET /entries/{id}` | log; own and group entries; one |
| `PATCH /entries/{id}`, `DELETE /entries/{id}` | author only |
| `GET /matches`, `GET /matches/{id}` | own matches |
| `POST /matches/{id}/consent` `{consent}` | step 1 |
| `POST /matches/{id}/share-name` `{share}` | step 2 |
| `POST /matches/{id}/end`, `POST /matches/{id}/report` `{reason, details}` | after step 1 |
| `POST /jobs/find-matches` | admin; the worker runs the same job daily |

## For other modules
- `api.py`: `find_matches(db, now=None)`, `export_user_data(db, user_id)`, `delete_user_data(db, user_id)`.
- Publishes `anomaly.matched` and `anomaly.introduced`, each only `{match_id}`. Consumes `user.deleted`.
- Notifications: `anomaly.match`, `anomaly.introduced`, `anomaly.connected`.
- Uses `moderation`, `requests`, `integrations`, `profile` and, if on, `seal`.

## Limits
Entries that share no word for what was studied are not compared, and the job holds all comparable entries in memory. That is
fine for thousands of entries, not for millions.

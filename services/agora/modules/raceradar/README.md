# raceradar: Race Radar

Tells a group when a new public preprint, or (only if both agree to find out) another group's private work, is close to
one of its drafts, without showing anyone's draft. Web screen: `/race-radar`.

## What the server can and cannot learn
- The draft's text is not sent. The browser (or `client.py`) sends SHA-256 hashes of its distinct words and of pairs of
  neighbouring words.
- Those hashes can be guessed by dictionary, so the server keeps only HMAC tags of them under a random key, sealed with
  `AGORA_SECRETS_KEY`. Draft labels, alerted papers and alert reasons are sealed too. A copy of the database alone
  therefore does not say what a group works on. It does show which subject areas a draft watches, how many distinct
  words it has, and which groups have matched.
- Whoever runs the server (or holds the database and that secret) can still test guessed words against the tags, and
  the server sees the hashes while a draft is being added. This is not end-to-end secrecy. A design that would not need
  that trust (private set intersection in confidential computing) is not built.
- If `AGORA_SECRETS_KEY` changes, a new tagging key is made. Drafts tagged under the old one are not compared:
  `needs_adding_again` asks the group to add them again, and their alerts say `unreadable`. Putting the old secret back
  brings them back. Nothing fails.
- No score is ever returned.

## Preprint watch
`watch.run_preprint_watch` (daily; `raceradar.retry_preprints` hourly for areas whose fetch failed): reads arXiv per
watched category from a cursor with a five-day look-back (papers are announced after their submission date), compares
each paper's public words with each draft's tags, and stores at most one alert per group and paper (10 per group per
run), with the public words that matched. One notification per group per run. Source: `source.py` (`ArxivSource` with
`AGORA_INTEGRATIONS_LIVE=1`; otherwise the declared fake `LocalSource`, and `GET /config` and the staff numbers say `preprints_live: false`: core has no fake-key
entry for this source). A pause goes before every request but the first. An area with more papers than one run reads is
marked `cut_short` (staff numbers `areas_cut_short`, `areas_failing`) and logged.
Matching is by shared wording (`scoring.py`): a paraphrase with none of the same words is missed.

## Matching between groups (double-blind)
Opt-in per draft. Daily, never at submission (2,000 drafts compare in a few
seconds: `scoring.close_pairs`); a draft must be 2 days old. Both groups are told in one transaction, with
the same text, only that a match exists. Admins have 14 days to agree; names (and admins' profiles) appear only when
both do. A "no", a deleted draft, a deleted group and silence look the same to the other side. No match between groups that share a
member or where anyone has blocked anyone on the other side (re-checked at consent and on every view). Every step is
sealed with `seal.api.seal_hash` when seals are on.

Against guessing: admins only; at least 25 distinct words (40 words and 25 word pairs to match groups); 5 drafts a day
and 6 matched drafts in 30 days per group (deleted ones count); 10 drafts a day per person; 10 active, 3 matched; the
same two groups at most once in 90 days; 3 open matches per group; 7-day pause after a match. A determined person with
several groups can still learn a little over weeks.

## Routes (`/v1/raceradar`; 404 for anyone outside the group; humans past the age check)
`GET /config` · `POST|GET /groups/{gid}/fingerprints` (add: admin) · `DELETE /fingerprints/{id}` (admin; forgets tags,
label and alerts) · `GET /groups/{gid}/alerts?dismissed&limit&offset` · `POST /alerts/{id}/dismiss` (any member) ·
`GET /groups/{gid}/overlaps` · `POST /groups/{gid}/overlaps/{oid}/consent` (admin) · `GET /admin/stats` (counts only) ·
`POST /admin/run-daily` (admin).

## api.py, jobs, events
`run_daily`, `run_preprint_watch`, `retry_preprint_watch`, `run_overlap_check`, `export_user_data`,
`delete_user_data`, `stats`. Jobs: `raceradar.run_daily` (core/jobs registry), `raceradar.retry_preprints`
(PERIODIC_JOBS). Consumes `user.deleted`, `group.member_left` (a group with no people left is forgotten; the daily job
does the same while events were off). Publishes notifications only (`raceradar.preprint|overlap|revealed`).

Fingerprints made before keyed tags (`scheme` 1) are converted on first use (`keyed.rekey_legacy`); their embedding
vectors are dropped.

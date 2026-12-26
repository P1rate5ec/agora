# matching

Research matching for Agora: a fingerprint per person, ranked suggestion cards with a data-only "why you match"
line, a cross-field boost, outcome logging with a small deterministic learner, and Collision of the Week.

## Defaults (the founder's choice, 2026-12-23)
Every piece keeps its own switch; unset means the default. Each is read from the environment on every call (restart api
and worker after a change).

| Choice | On by default | Back to the older behaviour |
|---|---|---|
| Shared co-authors are the main signal | network ranker (`network.py`), read through the co-author index | `AGORA_MATCHING_RANKER=classic`, `AGORA_MATCHING_COAUTHOR_INDEX=off` |
| Other fields have places in the list, not a score bonus | `crossfield.py` (one place in five, both rankers), `missing.py` (one in five for a need and offer fit) | `AGORA_MATCHING_CROSS_FIELD=bonus`, `AGORA_MATCHING_MISSING_VOLUME=off` |
| Cards say what two people have in common | `overlap.py` (members can opt out), `evidence.py` | `AGORA_MATCHING_OVERLAP=off`, `AGORA_MATCHING_EVIDENCE=off` |
| Word matching stays the text signal | the offline word embedder unless `AGORA_EMBEDDING_MODEL` is set | |
| Members can opt out of being recognised by co-authors | `recognition.py` | `AGORA_MATCHING_RECOGNITION=off` |

Off by default: `_MUTUAL`, `_VECTOR_INDEX`, `_EXPOSURE_CAP`, `_QUESTIONS`, `_NEW_FIT`. Fingerprints
made by an older version, or with another embedding model, are rebuilt after the upgrade (`textsim.py`, next section).

## Fingerprint (`fingerprint.py`, table `matching_fingerprints`)
Built from the bio, fields, methods, topics and open questions of `profile.api.matchable_profile` (private fields already
left out; no field names, and no goals, languages or career stage: those are rules, not research) plus title/abstract of
up to 30 works from `integrations.api.works_for`, embedded with `agora.core.embeddings.embed_one` (`EmbeddingType` column).
Structured labels stored alongside: `fields` (profile fields + OpenAlex topic `field`s), `topics` (profile topics +
OpenAlex topic names), `methods`, `keywords` (top words, never the character pairs of scripts without spaces), `coauthors` (work `coauthor_keys` minus the member's own keys:
`integrations.api.own_author_keys` + sign-in ORCID iD, and for works carrying none of those the keys on every one of them,
see `fingerprint.own_keys`), `needs` (tokens of open questions), `goals`, `languages`, `career_stage`. Agents,
banned/deleted and unknown users get no fingerprint. Rebuilt on `profile.updated`, `integrations.synced`,
`integrations.removed`, on first suggestions request, and via `api.refresh_fingerprint`.

**Private imports** (`deps.private_works`: the member's library, typed DOIs) count for the member's own matching only.
They go into `own_vector` (public text plus their titles and abstracts), which ranks who that member is shown
(suggestions, `api.fingerprint_vector` for their For you). `vector`, which is what everyone else is compared with, and
every label leave them out.

**What may be compared (`textsim.py`).** Word rules for every script are in `agora.core.embeddings`.
- `Fingerprint.index_version` holds `textsim.index_version()`: INDEX_VERSION plus a short hash of the active embedder and
  its word rules. Every text query and every pair compares rows of one version only, so an upgrade or a change of
  `AGORA_EMBEDDING_MODEL` never mixes two kinds of vector. A member's own stale row is rebuilt when they open
  suggestions (`fingerprint.current`), the others by the job `matching.reindex_stale` (200 a minute); until then they are
  left out of text matching and people search. The api and the worker must run with the same embedding settings.
- Fewer than `MIN_WORDS` (3) different words: no vector, similarity 0, not suggested by text; the empty list says what to
  fill in. A pair whose text similarity rounds to 0 and that shares nothing nameable gets the line
  `ranking.NOTHING_SHARED`, never "Similar research profile". A search without a word in it finds nobody.
- Words of different languages do not match each other with the word embedder; a multilingual model would be needed.

**Unverified works rule (H1):** a work with `unverified` not exactly `False` (identity claims, typed DOIs, every source
other than ORCID/OpenAlex with the signed-in iD; `deps.works_for` fails closed on a missing flag) feeds the member's
VECTOR only, so a newcomer with a claim still gets suggestions. It never contributes `coauthors` (no "you share N
co-authors", no co-author score feature), `topics`, `fields` or `keywords`, which reach other members as statements of fact
(why lines, cards, Collision bridges). 

## Ranking (`ranking.py`)
Candidates: `agora.core.db.nearest` over fingerprints, then hard rules: not self, not blocked either way
(`moderation.api.blocked_ids` + `is_blocked`), not connected (`requests.api.connections_of`) or pending
(`requests.api.has_pending`, both directions), active human users, compatible goals (same goal, or mentor<->mentee),
a shared language (when both list languages), not already skipped or saved. Retrieval starts with
`limit*5+10` nearest and, when the per-pair rules leave fewer than `limit`, fetches the next nearest batch (excluding
everyone already looked at) up to `service.MAX_POOL` (500) candidates, so filtered people cannot starve the list.

    score = w.sim*sim + w.cross*sim*cross + w.methods*m + w.topics*t + w.coauthors*c + w.complement*k

`cross` = 1 - Jaccard(field labels) when both have fields. Its weight is 0 unless the viewer asked for nearer or farther
people (`ranking.dialled`): other fields get places in the list (`crossfield.py`) instead of a bonus in every score. Shared counts are capped (methods/topics/coauthors at 3, complement at 2).
Defaults in `ranking.DEFAULT_WEIGHTS` (its `cross` = 0.6 sets the size of the dial, and is the old bonus).

"Why you match": built only from stored data, in this order: shared methods, shared co-author count, shared topics,
complementary skills (their method appears in your open questions), the field bridge; fallback is shared keywords or
"Similar research profile". The other person's methods/topics/fields are named only if
`profile.api.visible_profile(other, viewer)` shows them; the shared co-author count is named only when the viewer may
see something of the other person (it still counts in the score).

### Learner
Every outcome is stored in `matching_outcomes` with a snapshot of the pair features. Labels: save +1,
request_sent +1, request_accepted +2, fit_good +3, skip -1, fit_bad -3. For each feature f:
`w_f = default_f * clip(1 + LR * sum(label*(x_f - mean_f)) / sum(|label|), 0.25, 3.0)`.
Defaults are used until 20 outcomes exist; retrained every 10 outcomes (`ranking.maybe_retrain`), stored in
`matching_weights` (key "global"). Pure function: `ranking.learn_weights(list[(kind, features)])`.

Younger members (`moderation.api.teen_pair_allowed`): suggestions and Collision of the Week skip adult/younger-member pairs
that share no group. `search_people(..., viewer_id=)` hides younger members from adults without a shared group; with no
`viewer_id` younger members are left out (protective default for older callers).

## Network ranker (`network.py`, the default)
`AGORA_MATCHING_RANKER=classic` swaps `network.suggestions` for the classic path above. Design and measurements:
`docs/matching-redesign.md`.
- Two shelves bring their own candidates: `periphery_contact` (everyone who shares a verified co-author with the
  viewer, Adamic/Adar weighted: `1 / log(1 + members who list that co-author)`) and `same_shelf` (nearest vectors,
  up to `service.MAX_POOL` people in total).
- Signals are standardised over the viewer's eligible pool (no raw cosines, no per-model floor); network shelf order
  = `1.0 * z(network) + 0.25 * z(similarity)`; text shelf order = similarity. No cross-field bonus: `crossfield.place`
  makes sure each five places hold someone from another field, when somebody there has similar work.
- List = `NETWORK_SHARE` (0.6) of the places from the network shelf, spread through the list, the rest from the text
  shelf; a short shelf gives its places to the other. Cards carry `shelf`; a viewer who may see nothing of a person
  always gets `same_shelf` (the label is a fact about the person's publication record: fails closed, audit N4).
- People the viewer already publishes with (`known_colleague`): recognised from KNOWN author keys only (the viewer's
  sign-in ORCID iD and connected accounts found in the other's co-author list, or the other's sign-in ORCID iD found
  in the viewer's; never the `own_keys` guessing heuristic). They are kept out of both shelves and of the
  statistics and only fill places nobody else can take, and only when the viewer may see something of them.
- **Fail-safe rule (audit P2-4).** Known author identity = `integrations.own_author_keys` answered (not None) and
  the member's known keys (connected accounts + sign-in ORCID iD; never a name or the guessing heuristic) are not
  empty. (1) A viewer without a known identity gets the classic ranking (`service.classic_suggestions`, cards
  without `shelf`); each fallback adds 1 to `network.FALLBACKS["no_identity"]` and logs that total (no ids or
  names). (2) A candidate goes on the network shelf, and their co-author signal counts, only if they have a known
  identity, none of their keys is in the viewer's co-author list (else they are a `known_colleague`), and the viewer
  may see something of their profile; otherwise they are ranked on text alone (`same_shelf`) or not at all.
- **Scores (audit P2-5).** In every route that returns match cards (`/suggestions` in both modes, `/collision/current`)
  and in `api.search_people`, `score` is `ranking.display_score`: a text similarity in [0, 1] rounded to 0.05. It
  never contains the co-author signal (fused network number or the classic `coauthors` feature) and is not 0.0 by
  rule for known colleagues. Order and place never use co-authors of a person the viewer may see nothing of (classic
  drops the `coauthors` feature for them; network never retrieves, ranks or fills with them through co-authors).
- Card `why`: a need matches a method only when every word of the method is in the viewer's open questions
  (`network.complement_items`; classic matches on any shared word).
- Goals: collaborator / co-author / study group fit each other (`network.goals_compatible`); mentor <-> mentee as before.
- Every hard rule of the classic path applies unchanged (blocks both ways, connected, pending, skipped/saved,
  languages, younger-member rule, active humans), and cards go through the same `service.card` (audit N4).
- In this mode `fingerprint.refresh` reads co-authors from every verified work (classic: the newest 30).
- Not yet: the "people you already publish with" row in the mobile app (web Discover shows it), example
  cards, a needs index, the matching questions in the mobile app (see the design doc).

### The pieces and their switches (network mode only unless noted; measurements in `docs/matching-redesign.md`)
- **Co-author index** (`coauthor_index.py`, table `matching_coauthor_keys`: one row per member and co-author key,
  with the key as written and its normalised form, both indexed). Written with every fingerprint whatever the
  switch says, deleted with it; the migration fills it from the existing fingerprints and
  `coauthor_index.rebuild(db)` rewrites it. The ranker reads candidates from
  it instead of scanning every fingerprint: same answers (tested), about 9 times faster at 20,000 members.
- **Both-direction scoring** (`mutual.py`, `AGORA_MATCHING_MUTUAL=on`). The first 30 people of each shelf are
  re-ordered with the other person's view mixed in at half weight: on the text shelf, where the viewer stands
  among that person's 50 nearest members (one vector query per person); on the network shelf, the share of that
  person's whole co-author weight the viewer accounts for (needs the co-author index; without it that shelf keeps
  its order). `AGORA_MATCHING_VECTOR_INDEX=on` asks the text shelf's 30 questions in one query through an HNSW index
  (migration `c4e8a2d7f9b1`, Postgres only): 25 ms instead of 1.6 s at 20,000 members. The index is on the expression
  `vector::halfvec(dim)`, so no other query can use it and every other list stays exact. Nobody is added or removed, nothing is stored, and the other view is never returned. Turn it on
  together with the index: measured without it, accuracy does not move.
- **Exposure cap** (`exposure.py`, `AGORA_MATCHING_EXPOSURE_CAP=<n>`, 0 = off, suggested 20). A person who was
  already in n members' lists this ISO week waits behind everyone who was not; they still appear when a list
  cannot be filled without them. Stored: `matching_exposure` (person, week, one count: never who saw them) and
  `matching_exposure_counted` (viewer, last week counted, so a reload is not counted twice; never whom they saw).
  No (viewer, person) pair is written. Counts are in the member's data export (`shown_in_lists`), deleted with
  the account, and purged after 8 weeks (job `matching.exposure_purge`). `known_colleague` fill-ins are not counted.
- **People you already publish with** (`colleagues.py`, `GET /colleagues`). The people the ranker sets aside, as
  their own list: recognised from known author keys in either direction, same hard rules as a suggestion except
  goals and languages, never a person the viewer may see nothing of, empty for a viewer without a known identity
  and in classic mode. A member whose account name their co-authors would not
  recognise is linked to their record by this list (and by the `known_colleague` label) unless they opt out (next).
- **Opt-out from being recognised by co-authors** (`recognition.py`, on by default, table
  `matching_recognition`, both rankers). A member who opts out is, for everybody else, a stranger with the same text:
  no "you share N co-authors", no `periphery_contact` / `known_colleague` label, no evidence line, not in anybody's
  colleagues list, and no co-author signal in any order or stored outcome. Their co-author keys are erased from the
  fingerprint and the index; `fingerprint.refresh` and `coauthor_index.rebuild` never write them again, and the
  rankers also ignore any that were left. It works both ways: they get the classic ranking without co-authors and an
  empty colleagues list. A stored opt-out holds whatever the switch says. Not covered: text similarity still
  includes their works, and conflict-of-interest checks in other modules read `integrations.api.coauthor_keys`.
- **Missing Volume shelf** (`missing.py`, on by default). One place in five (3rd, 8th, ...)
  goes to a person with a need and offer fit in either direction: every word of an offer (a method, or an `offers`
  answer) is among the other person's need words (their open questions, or a `wants` answer), and the seeker does
  not list it already. Card `shelf: "missing_volume"`. Only people already in the ranker's candidate pool, same
  hard rules, label fails closed. Not measurable on the publication test set (no needs there: lists identical).
- **Card evidence** (`evidence.py`, on by default, both rankers). Each card gets `evidence`: up to 4
  `{kind, text}` reasons (`coauthors`, `methods`, `offers`, `wants`, `topics`, `fields`). Same fail-closed rules as
  the `why` line; an answer to the matching questions is named only at level `shown`.
- **What two people both list** (`overlap.py`, on by default, table `matching_overlap`, both rankers). The reasons on a card
  may name the fields, methods and topics that both people list, although the profile level "matches" shows them to
  connections only. Only items of the profile taxonomy, never a member's own words (somebody could guess those by adding
  them to their own profile); never a field kept for followers or private; never for younger members. It changes neither
  the card's headline and `fields` nor what counts as "may see something of the person". Collision of the Week does not use it.
- **Matching questions** (`answers.py`, `AGORA_MATCHING_QUESTIONS=on`, table `matching_answers`, both rankers).
  Optional questions: `offers` ("What could you help someone with?") and `wants` ("What are you looking for?"), up to 8
  answers of 80 characters each, moderated; `importance` per wish (`low` / `normal` / `high`: orders the Missing Volume
  shelf); and `distance`, 1 (my own field) to 5 (as far as possible), 3 = no preference: moves the member's own list
  only (network: the text part of both shelves; classic: multiplies the cross-field weight). Each has a level chosen by the member: `shown` (used and may be
  named on cards), `matching` (default: used, never shown or named), `off` (kept, not used). Read only by the
  Missing Volume shelf, card evidence and (`distance`) the two rankers; asked on Discover and in an optional
  onboarding part on web; never embedded, never sent to a language model; in the data export
  (`answers`) and deleted with the account.

## The notice "new people fit your work" (`newfit.py`, `AGORA_MATCHING_NEW_FIT=on`, off by default)
A member may ask to be told when new people fit (table `matching_new_fit`: the choice and three times, never who was
found; starts off for everyone). Job `matching.new_fit` (hourly) gives each of them one look a week.
- New: `Fingerprint.ready_at` (set once, when the profile first has a field, topic or paper and at least 3 of the parts
  in `parts.py`) is later than the member's last notice and their last `GET /suggestions`, and at most 8 weeks ago.
- Fit: `service.ranked`, the order Discover would show now, from the same code path (no copied rules, no exposure
  counted; `known_colleague` fill-ins left out). Strong: a place, never a similarity number: in the first 10 AND in the
  best quarter of everyone ranked for this member, with something in common. So with fewer than 12 people to rank
  nobody is told anything yet.
- At least 3 strong new people, else nothing is said and they are counted with later ones. One person who joined is
  never announced: the look is on the member's own weekly day whatever came of the last one, the notice holds a number
  only (`data: {count}`), and Discover marks nobody as new.
- Kind `matching.new_fit`: normal notification settings, pause (the look waits), quiet hours, unsubscribe; turning the
  notice off drops one that is queued (`notifications/sendcheck.py`). E-mail once `email` is on for the kind.
- A run stops after `RUN_SECONDS` (60); who is left comes first in the next one. Cost at 5,000 made-up members: `docs/matching-redesign.md`, section 11.

## Empty list (`emptystate.py`, words in `emptytexts.py`; always on)
`GET /empty-state` says why there is nobody to show: `profile_hidden`, `profile_thin`, `more_people`, `few_members` (under
20 matchable members), `all_seen`, `no_fit`; then facts and next steps, in English or French. About other people it only
ever says "not many" or "fewer than five" (which nobody at all is too), counted without looking at blocks, so the
answer does not change when somebody blocks the member. Numbers are the member's own skips and saves.

## Test seeding (`devseed.py`, `devseed_data.py`; TEST DEPLOYMENTS ONLY)
`python -m agora.modules.matching.devseed --accounts a,b,c,d,e[,...] [--dry-run | --remove] [--state PATH]` writes a
synthetic, deterministic research community (invented `synthetic:A0001` author keys, templated titles, no real people
or papers) for 5 to 12 EXISTING test accounts, through `profile.service.apply`, `integrations.service.connect/sync` (an
in-process fake OpenAlex client; verified works under a synthetic ORCID iD in an unissued range) and
`matching.api.refresh_fingerprint`. The first account is the viewer; roles and the expected result are in
`devseed_data.py` (colleague set aside, two-shared-co-author member first on the network shelf, same-topic member on
the text shelf, unrelated member low). Refuses unless `AGORA_ALLOW_DEV_SEED=1` and (not production, or
`AGORA_TEST_DEPLOYMENT=1`, which `infra/deploy/test-server/setup.sh` writes); only accounts whose e-mail name starts
with `e2e-`, `weblive-`, `tester`, `persona-`, with no ORCID iD, works or connections of their own. `--remove` restores the
snapshot taken on the first run (profile, ORCID iD, fingerprint presence), kept in the database (`matching_devseed_state`)
so any container can undo it (`--state` only imports a file from an older version), gives back the syncs the seed
counted, and drops Collisions of seeded accounts made since the seed with their notifications. Events and chat/feed
mirror jobs the writes caused are not undone. Walk: `infra/deploy/test-server/e2e.sh matching-network`.

Names (audit B9, matching side): cards, the saved list and Collision of the Week show `service.shown_name(visible)`,
the `display_name` of the profile as the viewer may see it ("Member" when unknown or absent), never `User.display_name`
directly. The remaining gap is in `profile.service.filtered` (a hidden name falls back to the account name).

## Routes (under `/v1/matching`)
- `GET /suggestions?limit=10` -> `{items: [{user_id, display_name, score (text similarity 0..1 in steps of 0.05; not
  a rank), why, headline (visible career stage + fields), fields, cross_field, shared_methods, shared_topics}]}`
  (AI agents get an empty list; with the network ranker each item also has `shelf`)
- `GET /colleagues?limit=10` -> `{items: [...]}`: same card shape with `shelf: "known_colleague"`; network ranker
  only, otherwise always empty (`colleagues.py`)
- `GET /recognition` -> the member's own `{enabled, recognised}` (`{enabled: false}` when not offered);
  `PUT /recognition` `{recognised}` (humans only; 404 when not offered and nothing to undo)
- `GET /overlap` -> the member's own `{enabled, shown}` (`{enabled: false}` when not offered, or for a younger member);
  `PUT /overlap` `{shown}` (humans only; 404 when not offered)
- `GET /answers` -> the member's own `{enabled, offers, wants, importance, distance, levels, limits}` (`{enabled: false}`
  when `AGORA_MATCHING_QUESTIONS` is off); `PUT /answers` `{offers?, wants?, importance?, distance?, levels?}` (humans only; 404 when off,
  400 when moderation refuses the text). Nobody can read another member's answers through any route.
- `GET /empty-state?lang=en|fr` (humans only) -> `{reason, title, text, facts: [{kind, text, count?}], steps: [{kind, label,
  hint, path, count?, field?, parts?: [{key, label, path}]}], new_fit}`. `path` is a page of the web app; steps without one
  are actions: `undo_skips` (`DELETE /skips`), `new_fit_notice` (`PUT /new-fit`), `show_more` / `check_again` (load the
  suggestions again). Clients leave out kinds they do not know.
- `GET /new-fit` -> `{enabled, wanted}` (`{enabled: false}` when not offered); `PUT /new-fit` `{wanted}` (humans only; 404
  when not offered)
- `DELETE /skips` -> `{ok: true, restored}`: undo every skip that still counts (`restored`: how many the member had)
- `POST /suggestions/{user_id}/save` | `/skip` (humans only; 400 self, 404 unknown/blocked)
- `DELETE /suggestions/{user_id}/save` -> `{ok: true, saved: false}` (undo save; records `unsave`) and
  `DELETE /suggestions/{user_id}/skip` -> `{ok: true, skipped: false}` (undo skip: deletes the pair's skip outcomes, so
  the learner forgets it too). Humans only, idempotent, never a 404 (no oracle), nothing published or notified.
- A skip keeps a person out of suggestions for `AGORA_MATCHING_SKIP_DAYS` (default 90, 1-3650), then they may be
  suggested again (the outcome row stays as learning history). The skipped person is never told.
- `GET /saved` -> `{items: [{user_id, display_name, saved_at, why, headline, fields}]}` (blocked people hidden)
- `/suggestions` leaves out the member's Collision of the Week partner for THIS ISO week (they are shown in the collision card); the list is refilled with the next candidate. Partners from earlier weeks can be suggested again (review 2 finding 5; `collision.current_row` / `current_partner` is the one rule for both).
- `POST /collision/opt-in` | `/collision/opt-out` (humans only) -> `{opted_in}`
- `GET /collision/current` -> `{opted_in, collision: {week, user_id, display_name, bridge, score} | null}`: only this ISO week's Collision (null once the week is over and until the next run pairs the member).

## Collision of the Week (`collision.py`)
`run_weekly_collisions(db, now) -> list[Collision]`: among opted-in active humans, pairs with disjoint field labels
and similarity >= 0.08, not blocked/connected/pending, rule-compatible; greedy by score; each person at most one per
ISO week; a pair never repeats (`pair_key` unique). Stores rows in `matching_collisions`, notifies both via
`agora.core.notify` (kind `matching.collision`) with a perspective-specific, visibility-filtered bridge line.
Scheduling is not wired here: a worker/cron should call it weekly (e.g. Monday 09:00 UTC).

## `api.py`
For the anonymous staff Launch figures only (`staffaudit/README.md`): `suggestion_times(db)`: member ids, counts and times, never content.

- `refresh_fingerprint(db, user_id) -> None`
- `fingerprint_vector(db, user_id) -> list[float] | None` (the member's own, private imports included: rank only their own lists with it)
- `similarities(db, a, others) -> dict[str, float]`: `similarity` for many members, in two queries
- `similarity(db, a, b) -> float` (cosine; 0.0 also means unknown: a fingerprint is missing, too thin or not rebuilt yet)
- `search_people(db, text, exclude_user_ids=(), limit=20, viewer_id=None) -> list[{user_id, score, why}]` (active humans only, never
  members who turned "appear in search" off, and nobody when that setting cannot be read;
  callers must still apply their own block checks for the asker)
- `fields_of(db, user_id) -> set[str]` (lower-cased labels)
- `recognised_by_coauthors(db, user_id) -> bool`: False = do not tell anyone they share a co-author or paper with them
- `coauthor_conflict(db, candidate_id, other_ids, label) -> str | None`: the co-author part of a conflict-of-interest
  check. A shared co-author always counts; it is named only when both people allow being recognised by co-authors, else
  (and when the record cannot be read) the reason is "could not be confirmed as independent of <label>"
- `new_fit_wanted(db, user_id) -> bool`: is the new-people notice on now (asked by notifications before sending one)
- `export_user_data(db, user_id) -> dict`, `delete_user_data(db, user_id)`

## Events
Consumed: `profile.updated`, `integrations.synced`, `integrations.removed` {user_id}; `user.deleted` {user_id} (deletes everything incl.
rows where the person is the other side); `interview.rated` {rater_id, other_id, good_fit};
`request.created` / `request.sent` {from_user_id, to_user_id}; `request.accepted` {from_user_id, to_user_id}
(recorded as the accepter's outcome).
Published: `matching.fingerprint_updated` {user_id}, `matching.collision_created` {user_a, user_b, week}, `notify`.

## Not done / stubbed
- Career stage and availability are stored but not used as hard rules yet.
- Cold start: people with no profile text and no works get no suggestions (empty list); no popularity backfill.
- Mastodon follows/likes do not feed matching yet. pgvector path is untested (SQLite in tests).

## Privacy (third-pass audit N4, 2026-12-07)
- The fingerprint uses only fields the member lets matching use (`profile.api.matchable_profile`: every field not marked
  private); no fallback to the raw profile. A member who marked every research field private (`hidden_from_matching`) gets
  no vectors and no labels: never suggested, never found by meaning.
- `public_vector`: embedding of what a signed-out stranger may see (`profile.api.public_profile_text`; no works).
  `search_people(..., viewer_id=, basis=)`: with a viewer the default basis is "public" (typed queries can never confirm
  a hidden field); "matching" (the full fingerprint) is for queries built from the asker's own profile (feed suggestions,
  personal-agent suggestions). Without a viewer the default stays "matching" (system callers; `why` uses the public view).
- `why`, `shared_methods`, `shared_topics`, `fields`, `cross_field`, Collision bridge lines (stored and shown) name only
  what `profile.api.visible_profile(other, viewer)` shows; unknown visibility names nothing (fail closed).
- Re-indexed on every `profile.updated` (visibility changes included). `index_version` + job `matching.reindex_stale`
  rebuild rows made before this change.

## Measuring match quality
The held-out co-author evaluation harness lives in `evaluation/` (never mounted as routes). See `docs/matching-evaluation.md`. Its results so far are in
`docs/matching-redesign.md`: publication records only, no members' ratings yet. `python -m agora.modules.matching.evaluation
multilingual` checks the word rules on invented short profiles in nine languages.

## Lists in batches
Suggestions load the per-pair rules once per request (`service.PairRules`: blocks either way, open requests via
`requests.api.pending_with`, age class via `moderation.api.minor_ids`) and the cards' visible profiles in one batch
(`deps.visible_profiles` -> `profile.api.visible_cards`). A helper replaced in `deps` (tests) is asked per member instead.
The network ranker still checks per pair.

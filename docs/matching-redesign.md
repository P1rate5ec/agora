# Matching redesign: findings and the network ranker (2026-12-11)

**Scope of every number here:** public bibliographic records of about 570 real authors in two narrow OpenAlex
slices (computational biology, chemical physics; `docs/matching-evaluation.md` describes the slices and the
held-out first-time co-author test). No Agora member, profile answer or onboarding question is involved. Three
cut-off years (2020, 2022, 2024; horizon 2 years) give 624 queries in 99 clusters; each list is picked from about
270 candidates, so random recall@10 is about 0.04. Intervals are 95% cluster bootstrap.

## What was measured

Through the production path (`service.suggestions`, word-overlap embedder, harness `run_production`):

| system | recall@10 | difference to today |
|---|---|---|
| classic (today) | 0.209 [0.174, 0.249] | |
| classic, `cross` weight 0 | 0.236 [0.200, 0.276] | +0.027 [+0.012, +0.043] |
| classic, `coauthors` weight 1.0 | 0.252 [0.214, 0.287] | +0.042 [+0.023, +0.062] |
| classic, `coauthors` 1.0 and `POOL_FACTOR` 60 (everyone scored) | 0.327 [0.277, 0.371] | +0.118 [+0.071, +0.158] |
| **network ranker, default (6 of 10 places from the network shelf)** | 0.293 [0.239, 0.355] | +0.083 [+0.030, +0.143] |
| **network ranker, `NETWORK_SHARE` 1.0** | 0.331 [0.274, 0.396] | +0.122 [+0.061, +0.186] |

Signals on their own (lab scorers, full candidate list, same queries):

| signal | recall@10 | difference to today |
|---|---|---|
| shared co-authors, Adamic/Adar | 0.324 [0.268, 0.388] | +0.115 [+0.056, +0.178] |
| TF-IDF, one text per person | 0.207 [0.171, 0.259] | -0.002 [-0.037, +0.047] |
| TF-IDF, per-paper best match | 0.179 [0.147, 0.228] | -0.030 [-0.069, +0.021] |
| OpenAlex topic labels | 0.110 [0.086, 0.147] | -0.099 [-0.133, -0.055] |
| logistic mix of all signals, trained on the other slice | 0.328 [0.285, 0.385] | +0.119 [+0.072, +0.177] |

Who the positives are: 76% of future first-time co-authors already share a co-author with the query (the network
shelf finds 41% of them in the top 10; word matching 22%). Of the other 24% the network finds none by definition
and word matching finds 13% (about 3x random): that is what the text shelf is for, and why the default list is
mixed although network-only scores higher on this test. 31% of positives have a different primary field (network
30%, words 17%). With nobody connected, about 5 of the top 10 by words and 6.5 by network are people the author
already published with: production only removes Agora connections, so a new member's list would be half old
colleagues until a "people you already publish with" rule exists.

### New server: nobody connected yet (added 2026-12-11, `lab5.py`)

The tables above treat an author's earlier co-authors as existing Agora connections (never suggested). On a new
server nobody is connected, so they compete for the ten places. Same 624 queries, production path, word-overlap
embedder; recall@10 still counts only future first-time co-authors:

| system | recall@10 | difference to classic | earlier co-authors in the top 10 |
|---|---|---|---|
| classic (today) | 0.144 [0.113, 0.186] | | 4.1 |
| network ranker, author identity unknown | 0.114 [0.088, 0.149] | -0.030 [-0.065, +0.004] | 5.7 |
| **network ranker, earlier co-authors set aside** | 0.288 [0.235, 0.350] | +0.145 [+0.092, +0.201] | 0.35 |

So the network ranker is only better on a new server when it recognises the people a member already publishes
with; without that rule it fills the list with them. The rule needs the member's own author key (sign-in ORCID iD
or a connected account), which every member with verified works has. In this run each author's keys come from
the dataset. The 0.35 that remain are probably pairs whose joint paper is in only one of the two authors' work
lists (the dataset caps works per author); in production the other member's sign-in ORCID iD is checked too, which
the harness users do not have. That cause is a guess, not checked.

## Reading it

- The co-author record is the strongest signal stored, and classic ranking mostly discards it: a small capped
  weight, and above all a retrieval cut (`limit*5+10` nearest vectors) that never looks at a person whose wording
  differs.
- The cross-field bonus costs recall here. Variety belongs in list slots, not in every pair's score.
- No change to text comparison (cleaner word statistics, per-paper vectors, best-paper matching) beat the classic
  word overlap on this test. The earlier recommendation to move to per-paper vectors is not supported for word
  matching. The real model (nomic-embed-text-v1.5, 256 dims, one vector per paper, first 512 tokens) was run on the
  2022 cut-off only (174 queries; classic 0.236 on those): mean of paper vectors 0.206 (-0.030 [-0.101, +0.061]),
  mean-centred 0.183, per-paper best match 0.176, words + model 0.207. It does not beat word overlap in any setup.
- Co-authorship is a proxy for "worth meeting" and rewards people who are already close. It cannot see a good
  conversation that never became a paper, and it under-rates matches beyond the network, which are the product's
  point. Two paper-heavy slices are not all of science; members without papers are not represented. Authors were
  selected on 2016-2021 activity, which leaks slightly into the 2020 cut-off for every system alike.

## The network ranker (`services/agora/modules/matching/network.py`)

The default since 2026-12-23 (`AGORA_MATCHING_RANKER=classic` turns it off). See the module README for the exact rules. In short: a network shelf
(shared verified co-authors, rarer ones count more) and a text shelf (nearest vectors) each bring candidates;
signals are standardised over the viewer's eligible pool; the list takes 60% of its places from the network shelf;
overlapping peer goals are compatible; every hard rule and the card privacy filter are the classic ones.
People the viewer already publishes with are set aside (they only fill places nobody else can take, shelf
`known_colleague`); the shelf label fails closed for a viewer who may see nothing of the person; a need matches a
method only on the whole method name.

Run the harness with it: `AGORA_MATCHING_RANKER=network python -m agora.modules.matching.evaluation evaluate ...`.

## Defects found in the classic path (not changed here)

1. `ranking.goals_compatible`: "collaborator" vs "co-author" or "study group" is incompatible (hard filter).
2. `ranking.complement_items`: any single word of an open question against any word of a method ("statistical
   model" matches "mouse model").
3. `ranking.cross_field`: Jaccard of free-text labels ("ecology" vs "ecology and evolution" = fully cross-field).
4. Shared methods/topics need identical strings; there is no shared vocabulary.
5. Cards: profile fields default to visibility `matches`, which means connections, so a suggested person sees
   only the career stage and "Similar research profile" (checked with two test members sharing a field, two
   methods and a topic).
6. Skip is permanent; career stage, availability and time zone are stored and unused; nothing models the other
   side's interest or limits how often one member is shown.

## Four more pieces behind their own switches (added 2026-12-13)

They were OFF by default when this was written; section 12 lists what is on since 2026-12-23. Module README: `services/agora/modules/matching/README.md`, "Further switches".

**Scope of every number below:** the same public-papers test set as above (about 570 authors in two hard-science
areas, 624 held-out first-time co-author queries, 99 clusters), new-server case (nobody connected, everyone has a
known author identity). Not Agora members. The exposure figures come from an offline model of the network ranker
written in numpy (`lab6.py`: it reproduces the real ranker's accuracy, 0.296 against 0.291), with every one of the
about 270 people per slice taken as a viewer once; the real code path was then run for accuracy (`lab7.py`).

### 1. Co-author index table (`AGORA_MATCHING_COAUTHOR_INDEX=on`)
Same answers as the scan, by construction and by test; through the real code path all 624 lists on the test set
are identical, person for person and place for place (`lab7.py`).
Speed, on Postgres with 20,000 made-up members of about 59 co-author keys each (a dense worst case: nearly
everyone shares someone with everyone): scan 1,117 ms per viewer (median of 20), index 126 ms. The migration filled
1.17 million index rows from those fingerprints in about a minute. Not measured: a real member base.

### 2. Both-direction scoring (`AGORA_MATCHING_MUTUAL=on`)
| variant (offline model) | recall@10 | change | most-shown person | never shown to anyone |
|---|---|---|---|---|
| network ranker as merged | 0.296 | | in 53 lists | 6.0% |
| both directions, whole list, harmonic mean | 0.307 | +0.011 [-0.008, +0.025] | 30 | 0.6% |
| both directions, whole list, own view + half of theirs | 0.311 | +0.015 [+0.001, +0.027] | 34 | 1.7% |
| **built: first 30 per shelf, their 50 nearest + hub share** | 0.304 | +0.008 [-0.005, +0.019] | 38 | 2.9% |

The whole-list forms need every member's view of every other member on each request, which production cannot
afford; the built form is the cheapest one that kept most of the effect (`lab6b.py` compares nine).
Real code path (`lab7.py`, recall@10, then recall@20):
- network ranker as merged: 0.291 [0.237, 0.355], 0.426
- both directions with the co-author index (text and network shelves): 0.299, +0.008 [-0.010, +0.024], 0.441
- both directions without the index (text shelf only): 0.290, -0.001 [-0.008, +0.005], 0.432

The real path agrees with the offline model (+0.008 in both). Without the index the switch does nothing useful
for accuracy, so turn the two on together.
Reading: accuracy does not get worse and may get slightly better (the gain is not significant); the clear effect
is fairness: about half as many people are shown to nobody.
Cost: up to 30 extra vector queries per suggestions call. On Postgres with 20,000 made-up members and no vector
index: about 0.5 s more per call (`mutual_speed.py`); at a few hundred members it is a few milliseconds.

### 3. Exposure cap (`AGORA_MATCHING_EXPOSURE_CAP=<n>`)
| variant (offline model) | recall@10 | change | most-shown person | never shown | share of all places taken by the top 5% |
|---|---|---|---|---|---|
| no cap | 0.296 | | 53 | 6.0% | 18.3% |
| cap 30 | 0.297 | +0.002 [-0.010, +0.012] | 30 | 5.2% | 14.6% |
| cap 20 | 0.293 | -0.002 [-0.016, +0.013] | 20 | 4.3% | 9.8% |
| cap 15 | 0.268 | -0.028 [-0.051, -0.007] | 15 | 2.9% | 7.3% |
| both directions (whole list, mild) + cap 20 | 0.303 | +0.007 [-0.011, +0.022] | 20 | 1.6% | 9.8% |

Reading: a cap at two to three times the list length costs no accuracy; a tighter one does. A cap protects the
most-shown people; it does little for people nobody is shown (both-direction scoring does that).
The model applies the cap over one round in which every member looks once; production counts per ISO week, and
a member's list is counted once per week. Only counts per person are stored, never who saw whom.

### 4. "People you already publish with" list (`GET /v1/matching/colleagues`)
No accuracy number applies: these are the people the ranker already sets aside (on the test set about four of a
new member's first ten under the classic ranking). The web Discover page shows the list under the suggestions when it is not empty (it never is unless the
network ranker is on); the mobile app does not show it yet.
A member can be given an opt-out from being recognised (built 2026-12-23, section 8).

## Three pieces that need members' answers (added 2026-12-13, all off by default)

None of these has an accuracy number, and none can get one from publication records: the test set has no open
questions, needs or offers, so the shelf is empty there and every list is identical with the switches on (a test
checks this). They need a rating test with design partners. What was checked is behaviour and privacy, by tests.

### 5. Missing Volume shelf (`AGORA_MATCHING_MISSING_VOLUME=on`, network mode only)
One place in five (the 3rd, 8th, 13th) goes to a person with a need and offer fit in either direction. A need
matches an offer only when every word of the offer is among the need words ("statistical model" does not match
"mouse model") and the seeker does not already list it. People where it fits both ways come first. Limits: it only
looks at the ranker's candidate pool (nearest by text plus network links), so a far-away person with the exact
offer is not found yet (a needs index would fix that); and a viewer without known author identity gets the classic
ranking, so the shelf does not reach them.

### 6. Evidence on cards (`AGORA_MATCHING_EVIDENCE=on`, both rankers)
Each card carries up to four separate reasons (shared co-authors, shared methods, what they offer that you asked
about, what they asked about that you work with, shared topics, a different field). The web card lists them under
"Why you match". Nothing is named that the viewer could not read on the person's profile, except an answer its
owner chose to show.

### 7. Two matching questions with a three-way choice (`AGORA_MATCHING_QUESTIONS=on`)
"What could you help someone with?" and "What are you looking for?", asked in a section of the web Discover page.
Per question the member picks: show on my match cards / use for matching only (the default) / keep but do not use.
A matching-only answer can put two people on each other's Missing Volume shelf, which tells each that some need
and offer fit, never which one; the page says so next to the choice. Of the ten questions in the design, these
two were built first; importance per wish and the "how far from your field" answer followed (section 9); the example
cards are not built. They live in the
matching module's own table, so the profile and its four visibility levels are untouched.

### Specter2, one run (2026-12-13, `lab8.py`)
Scope first: one cut-off (2022), 174 queries in 31 clusters, two hard-science slices, publication records, not
Agora members. Intervals are wide. Model: `allenai/specter2_base` with the `allenai/specter2` proximity adapter
(Apache-2.0 on its model card; built for paper-to-paper similarity), title and abstract, 512 tokens, 768
dimensions, one vector per paper (12,888 papers; about 53 minutes on 4 CPU cores).

| Text signal alone (recall@10) | Result | Against nomic (paired) |
|---|---|---|
| nomic, mean of a person's paper vectors (768 dims) | 0.221 [0.157, 0.323] | |
| Specter2, mean of a person's paper vectors | 0.222 [0.164, 0.306] | +0.001 [-0.049, +0.045] |
| plain words (tf-idf, one text per person) | 0.212 [0.141, 0.349] | -0.009 [-0.111, +0.080] |
| Specter2, centred | 0.186 | -0.035 [-0.119, +0.022] |
| Specter2, best-matching papers, centred | 0.176 | -0.045 [-0.113, +0.032] |
| words + Specter2 together | 0.256 [0.188, 0.383] | +0.035 [-0.021, +0.126] |

Reading: Specter2 and nomic are the same on this test (difference +0.001), and neither is distinguishable from
plain words. Words and Specter2 together look a little better (+0.045 [-0.014, +0.087] over words alone) but the
interval includes zero. So a model swap is not worth its cost (a second 440 MB model, a re-embed of every
profile, 768 instead of 256 dimensions); this agrees with the earlier finding that the co-author network, not
the text model, is where the accuracy is. The classic ranking as merged scores 0.153 on these 174 queries in the
new-server case; that row is not comparable with the 0.236 of the 2026-12-11 run (older code, different handling
of earlier co-authors), so the table compares text signals with each other only.

## Opt-out, two more questions, and cost at scale (added 2026-12-23, all off by default)

Same test set and caveats as above: 624 queries, about 570 authors in two hard-science areas, not Agora members. All
rows below are the new-server case through the real code path (`docs/matching-eval-results/2026-12-23-lab/`).

**With every switch off nothing changed.** 5,590 lists (83,850 cards) from the code before and after, both rankers:
0 differ, card for card (co-author index + both directions: 2020 cut-off only). With the new member settings
switched on but unused, 0 of 624 lists change in either ranker.

### 8. Opt-out from being recognised by co-authors (`AGORA_MATCHING_RECOGNITION=on`)
Rules: module README. What it costs, if a random share of members opts out (network ranker, recall@10):

| opted out | everyone | those who opted out | everybody else | cards that link an opted-out member to a co-author |
|---|---|---|---|---|
| nobody | 0.291 | | 0.291 | |
| 10% | 0.238 (-0.052 [-0.082, -0.028]) | 0.112 | 0.254 | 0 |
| 25% | 0.193 (-0.098 [-0.140, -0.068]) | 0.110 | 0.219 | 0 |
| 50% | 0.141 (-0.150 [-0.203, -0.106]) | 0.109 | 0.171 | 0 |

Reading: it holds, and it is not free. A member who opts out gets the classic ranking without co-authors, and
others lose some accuracy too, because opted-out people can only be found by text and earlier co-authors among them
take places again. So: offer it, keep "recognised" as the default, and say what it costs. Different members opt out
in each row, so compare the columns with care.

### 9. Importance per wish and "how far from your field" (`AGORA_MATCHING_QUESTIONS=on`)
Importance cannot be measured here (no wishes in publication records). The distance answer can: every author is
given the same answer. "Label distance" is 1 - overlap of the two people's field labels, averaged over the top ten.

| answer | classic: recall@10 | label distance | network: recall@10 | label distance |
|---|---|---|---|---|
| 1 my own field | 0.159 (+0.016 [-0.007, +0.038]) | 0.45 | 0.296 (+0.005 [-0.015, +0.024]) | 0.43 |
| 2 | 0.164 (+0.021 [+0.005, +0.033]) | 0.51 | 0.304 (+0.013 [-0.002, +0.030]) | 0.46 |
| 3 no preference | 0.144 | 0.55 | 0.291 | 0.53 |
| 4 | 0.146 (+0.002 [-0.009, +0.010]) | 0.57 | 0.282 (-0.009 [-0.026, +0.002]) | 0.59 |
| 5 as far as possible | 0.133 (-0.011 [-0.028, -0.000]) | 0.58 | 0.278 (-0.012 [-0.030, +0.001]) | 0.63 |

Reading: the answer moves the list the way it says, at a small cost in accuracy at the far end. It is a mild control:
the number of people with a different MAIN field barely moves (about 3 of 10 at every setting), because publication
records give each author many field labels. In the classic ranking the far end does almost nothing. Answer 2 in the
classic ranking is exactly "no cross-field bonus", so it also re-measures that change on today's code.

### 10. Both directions at 20,000 members (`AGORA_MATCHING_VECTOR_INDEX=on`)
Postgres 16 + pgvector in a container, idle 4-core machine, 20,000 made-up members in 200 uneven topics, 30 people
per call (`reverse_speed.py`, and the real function on the migrated schema in `mutual_index_speed.py`):

| way to ask | time per call (median) | agrees with the exact answer |
|---|---|---|
| one query per person (as built 2026-12-13) | 1,404 ms (real function 1,595 ms) | exact |
| one counting query, no index | 3,207 ms | exact |
| HNSW index, `ef_search` 100 (built) | 24 ms (real function 25 ms) | 99.0% in or out of the top 50 |

The unindexed form costs 1.6 s here, not the 0.5 s measured on 2026-12-13; why was not looked into. With
the index the first ten of the text shelf were identical for 19 of 21 viewers. On 19,248 real paper vectors: 30 ms,
98.2%. On pure random vectors the index is poor (63%): it relies on members forming topics. Cost: 16 MB, about 1 ms
per profile update, 2 to 18 s to build. The index is on an expression only this query uses: an ordinary index on the
column would have made every existing suggestion list approximate, a default change nobody measured.

### 11. "New people fit your work" (`AGORA_MATCHING_NEW_FIT=on`, both rankers)
A weekly notice with a number and no names, for members who ask for it. Rules: module README and `newfit.py`. "Strong"
is a place (first 10 and best quarter of everyone ranked for that member), for the reason given above: raw cosines
cannot be compared between members or models. How often real members would be told, and whether they agree that
those people fit, is not measured: there is no such data yet.

Cost (`new_fit_speed.py`): 5,000 made-up members, all of them wanting the notice and all due at the same moment, 250 new
people that week, Postgres + pgvector in a container on a 4-core machine that was busy with other work. Runs of 500
members, without the time limit:

| case | members | one run of 500 | per member | queries per member |
|---|---|---|---|---|
| classic ranker | 5,000 | 29.5 s (longest 32.3 s) | 59 ms | 24 |
| network ranker, co-author index | 1,000 | 327 s (longest 343 s) | 655 ms | 885 |
| network ranker, scan | 500 | 350 s | 700 ms | 827 |
| quiet week (two new people), classic | 5,000 | 1.2 s | 2 ms | 4 |

The network ranker is this slow for Discover too: it asks "may this viewer see them, and do we know who they are" one
candidate at a time, four queries each. The made-up members share many co-authors, which makes it worse than it may be
for real ones. So a run also stops after 60 seconds and the next hourly run goes on with whoever waits longest: with
the network ranker one such run took 61.8 s for 91 members, about 15,000 a week at that rate.

### 12. What is on by default since 2026-12-23 (the founder's choice)
The network ranker with the co-author index, places for other fields instead of the score bonus, the Missing Volume shelf,
evidence and "what you have in common" on cards, and the co-author opt-out. Switches: module README, "Defaults".
Same test set and caveats as above (624 queries, not Agora members), new-server case, real code path (`lab10.py`):

| lists | recall@10 | change |
|---|---|---|
| classic, as members had until now | 0.144 | |
| **new defaults, member with a known author identity** | 0.290 | +0.146 over classic |
| network ranker without the other-field places | 0.291 | the places cost -0.001 [-0.003, 0.000] |
| **new defaults, member without a known author identity** | 0.164 | +0.021 [+0.005, +0.032] over classic |

Reading: a member who signed in with ORCID or connected an author account gets about twice as many real future
co-authors in the first ten; everybody else gets a small gain, from dropping the cross-field bonus. The kept places
changed only 29 of 624 lists here, because nearly everyone in these two narrow slices shares a field label, so their
effect on a mixed membership is not measured. "What you have in common" and the Missing Volume shelf have no
number either: the test set has no profile answers.

## Next steps (design doc: project thread "Find a better way to match researchers")

1. Show the "people you already publish with" list in the mobile app (web: done); whole-term need/offer matching in
   the score (today: card text only, network mode only).
2. Missing Volume: a needs index (reach beyond the candidate pool), a shared vocabulary for offers and needs, the
   shelf for members without author identity (most of a new server); example cards; the questions and the
   opt-out in the mobile app.
3. Newcomer slots.
4. Wider offline test (3 fields incl. one outside the hard sciences, about 2,000 authors each), then a blind
   design-partner rating test.
5. Network ranker: ask the visibility and identity of all candidates at once instead of one by one (section 11).

## Reproduce

`docs/matching-eval-results/2026-12-11-lab/`: `lab.py` (scorers), `lab2.py` (classic knobs, signals, learned mix),
`lab3.py` (near/far analysis), `lab4.py` (network ranker through the production path), `lab5.py` (new server: nobody connected), result summaries. They need
`scikit-learn` and `scipy` on top of the dev install and the two dataset files (not in git; see
`docs/matching-evaluation.md`). Example, from `services/`:
`python ../docs/matching-eval-results/2026-12-11-lab/lab4.py 2020,2022,2024 <compbio.json> <compchem.json>`.

`docs/matching-eval-results/2026-12-13-lab/`: `lab6.py` (both directions and exposure caps, offline model),
`lab6b.py` (affordable forms of both directions), `lab7.py` (the switches through the production path),
`index_seed.py` + `index_speed.py` (scan against index on Postgres), result summaries.

`docs/matching-eval-results/2026-12-23-lab/`: `lab9.py` (before/after identity check, opt-out, distance answer), `lab10.py` (older against new defaults),
`lab9_cross.py` (label distance), `reverse_speed.py` and `mutual_index_speed.py` (both directions at 20,000 members),
`new_fit_speed.py` (the weekly notice at 5,000 members),
`r-switches-2026-12-23.json`.

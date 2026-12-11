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

Off unless `AGORA_MATCHING_RANKER=network`. See the module README for the exact rules. In short: a network shelf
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

## Next steps (design doc: project thread "Find a better way to match researchers")

1. Index table for co-author keys; a separate "people you already publish with" row in the app (the ranker already
   sets them aside); whole-term need/offer matching in the score (today: card text only, network mode only).
2. Missing Volume shelf from new offer/need questions with a shared vocabulary; per-answer privacy choice
   (shown / used for matching only / not used).
3. Both-direction scoring, weekly exposure caps, newcomer slots.
4. Wider offline test (3 fields incl. one outside the hard sciences, about 2,000 authors each), then a blind
   design-partner rating test before any default changes.

## Reproduce

`docs/matching-eval-results/2026-12-11-lab/`: `lab.py` (scorers), `lab2.py` (classic knobs, signals, learned mix),
`lab3.py` (near/far analysis), `lab4.py` (network ranker through the production path), `lab5.py` (new server: nobody connected), result summaries. They need
`scikit-learn` and `scipy` on top of the dev install and the two dataset files (not in git; see
`docs/matching-evaluation.md`). Example, from `services/`:
`python ../docs/matching-eval-results/2026-12-11-lab/lab4.py 2020,2022,2024 <compbio.json> <compchem.json>`.

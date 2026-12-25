# Blind rating test of matching

A kit for asking 15 to 20 researchers whether the people matching suggests are worth a conversation.
`FOUNDER_GUIDE.md` is the plain-language guide, `CONSENT.md` the text raters accept (shown on their page),
`PREREGISTRATION.md` the decision rule (`rule.py` holds its numbers).

It complements the offline evaluation in `services/agora/modules/matching/evaluation/`
(`docs/matching-evaluation.md`), which scores held-out co-authorship; this one asks people.

## Run it (repository root, services virtualenv)

```sh
K="services/.venv/bin/python scripts/matching_rating/kit.py"
# Trial with invented people
$K sample   --out /tmp/rating/profiles.json
$K build    --profiles /tmp/rating/profiles.json --out /tmp/rating/kit --delete-by 2030-01-31 --contact "the organiser"
$K simulate --kit /tmp/rating/kit --scenario planted   # or null, noise; synthetic kits only
$K analyze  --kit /tmp/rating/kit --comments
```

For real raters give `build` your profiles file and an `--out` folder outside the repository (enforced), then send
`pages/rating-R__.html`, put the returned JSON files in `<kit>/results/` and run `analyze`. `build` never writes over
an existing kit: the pages already sent must keep matching the answer key. Options: `--per-arm` (6), `--repeats` (4),
`--seed`. Nothing uses the network. With `AGORA_EMBEDDING_MODEL` set, "current defaults" uses that model, as the
server would: set it to match the server being tested.

## Profiles file

```json
{"meta": {"synthetic": false},
 "people": [{"id": "p01", "name": "...", "basis": "consented", "rater": true, "may_be_shown": false,
             "keys": ["ORCID iD or author id"], "knows": ["p07"],
             "career_stage": "", "affiliation": "", "bio": "", "fields": [], "methods": [], "topics": [],
             "open_questions": [], "languages": [], "goals": [],
             "works": [{"title": "", "abstract": "", "year": 2025,
                        "topics": [{"name": "", "field": ""}], "coauthor_keys": ["..."]}]}]}
```

- `basis`: `consented` or `public`. Raters must be `consented`.
- `may_be_shown`: a rater is suggested to other raters only when true. Everyone else can be suggested.
- `keys` and `works[].coauthor_keys` must use the same kind of id. Without a rater's `keys`, current defaults fall
  back to the ranking without co-authors, as they would for a member (the build warns).
- `knows`: people the rater already works with but the papers do not show. Co-authors are set aside automatically.
- E-mail addresses and control characters are removed from all text.

## The four arms

All draw from the same people: never the rater or someone they already publish with, and only people the goal and
language rules allow.

| arm | what it is |
|---|---|
| `current` | `matching.service.suggestions` with every `AGORA_MATCHING_*` switch unset; top of a list of 10 |
| `words` | nearest by the offline word embedder alone |
| `coauthor` | shared co-authors alone (the network ranker's Adamic/Adar score); may be short or empty |
| `random` | random people sharing a field with the rater, others only when too few do |

The page shows a person the same way whatever arm chose them: no reason, score, rank or co-author information. The
answer key (which arm chose whom) stays in `PRIVATE_answer_key.json`.

## Limits

- Tests: `cd services && .venv/bin/pytest tests/matching_rating -q`. The simulations show that the analysis recovers
  planted preferences and rarely names a winner when there is none; they say nothing about matching quality.
- What 18 raters can show, on the invented community: with no real difference a winner was named in 1 to 2 runs of
  100; a true gap of 28 points was found almost always, 14 points about 6 times in 10, 11 points about 3 in 10.
- Short profiles are not the product's cards, and a rating is not a conversation.
- Page checked in Chromium at phone and desktop widths. Not checked on iOS or Android file viewers, Safari or
  Firefox. If saving fails, the page offers the results as text to copy (save it as a `.json` file in `results/`).

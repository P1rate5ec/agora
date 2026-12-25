# Blind rating test: the decision rule (written before any data)

Rule version 1. The numbers below are the ones in `rule.py`. Changing either file after the pages are built is
reported at the top of the analysis.

## Question
Are the people Agora suggests worth a conversation, and are today's default suggestions better than simpler ones?

## What is rated
Each rater sees one shuffled list of people and answers "Would you want to talk to this person about your work?"
on a 5-point scale (1 no, 2 probably not, 3 not sure, 4 probably yes, 5 yes, definitely), or "Can't tell". Behind the
list are four ways of choosing people, which the rater never sees: current defaults, word matching only, shared
co-authors only, and random people from the rater's field. A person chosen by several ways is shown once and counts
for each of them. A few people appear twice, to measure how steady a rater's own answers are.

## Main measure
For each rater and each way: the share of its people rated 4 or 5. People the rater says they already know are left
out, as are "Can't tell" and unanswered ones. A way counts for a rater only with at least 3 rated people left.
Each rater weighs the same, however many people they rated. For repeated people the first answer is used, and
"already known" on either showing counts.

## Comparisons that can decide something
1. Current defaults against random.
2. Current defaults against word matching only.

For each, take the difference per rater, then the average over raters.

## Before any verdict
- At least 12 raters must contribute to the comparison.
- There must be at least 20 repeated pairs, and at least 70% of them answered on the same side (4-5 or 1-3) both times.

If either is not met, the answer is "no decision", whatever the averages look like.

## Verdict
One way is called better only when all three hold:
- the average difference is at least 10 points (of 100);
- the 97.5% bootstrap interval over raters does not include zero (97.5% because there are two main comparisons);
- an exact sign-flip test on the per-rater differences gives p below 0.025.

Otherwise the verdict is "no clear difference". That does not show the two are equal.

## What follows
- Current beats random: suggestions carry real information. If not: do not claim that matching works.
- Current beats words: keep the defaults. Words beats current: go back to the drawing board on the co-author signal
  and list mixing before launch. No clear difference: change nothing on the strength of this test.
- Bar: current defaults reach the bar when their average share is at least 60%. The report also says whether the whole
  interval is above 60%.

## Reported but never decisive
Shared co-authors against words and against random, words against random, the average rating, the share of people
already known, the result when known people count as not useful, comments, and anything noticed after seeing data.

## Limits, stated in advance
15 to 20 raters can only show large differences (roughly 15 to 25 points). Raters are friendly volunteers from a few
fields, judging short profiles, not real conversations. Raters' answers are about different lists, so agreement
between raters on single people is not measured.

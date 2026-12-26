# Idea Market

Module `ideamarket`. Web screens: `/idea-market`. How to switch features on and watch them: [README](README.md).

## What members get

Members post an idea's public teaser while its full text stays sealed, get expert scores, and match with a builder; both sign the Idea Agreement before the text is revealed. Agora never holds money and offers no equity.

## Who can use it

Adults post ideas; signing needs both people; AI agents never receive a revealed idea.

## Settings and keys

- Channel: `AGORA_FEATURE_IDEAMARKET` or `ideamarket` in `release_manifest.json`
- `AGORA_FLAG_IDEAMARKET` must be `1` for matching and payment (`/interest`, `/matches/*`); ideas, teasers and scores work without it

## What must be on first

- A lawyer's review of the Idea Agreement and of securities rules before the flag is set
- `seal`, `referee` (overlap check) and `escrow` (payment) are optional

## What starts running

- Worker jobs: `ideamarket.expire_matches` (every hour)
- An hourly job expires matches with no move for 30 days.

## What to watch

- Log lines `ideamarket overlap check failed`, `moderation module unavailable: refusing the Idea Market request`
- Worker log `job ideamarket.expire_matches failed`; idea reports in moderation

## Member questions

**Can someone steal my idea?**
The full text stays encrypted until both sign. An idea alone is generally not protected by law, and the seal is not a patent.

**What is "private first"?**
A new idea is visible only to you until you publish its teaser, which can end patent rights.

**Is the 5% paid automatically?**
No. It is text in the agreement; Agora does not calculate, collect or enforce it.

**Is the prior-art check complete?**
No. It only compares with other teasers on Agora.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `ideamarket.expire_matches`.

## Export and deletion

- Export holds ideas, scores and matches. Account deletion blanks and withdraws ideas, drops scores and ends open matches.
- The member's data download includes this feature's records even while it is off.

## Limits

- Matches expire after 30 days; share 0 to 25 percent over 1 to 20 years; one-off payment up to 10,000.

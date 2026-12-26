# Who Has This Data?

Module `datafinder`. Web screens: `/who-has-this-data`. How to switch features on and watch them: [README](README.md).

## What members get

Groups list short data cards (kind of data, organism or material, size), and members search them without seeing which group holds what. If a member asks and the group agrees, both sides are named and a private conversation opens.

## Who can use it

Members who are people; group members add cards; a group admin or the card's author answers.

## Settings and keys

- Channel: `AGORA_FEATURE_DATAFINDER` or `datafinder` in `release_manifest.json`
- `AGORA_EMBEDDING_MODEL` (optional)

## What must be on first

- Nothing is required. A draft deal for the data needs `escrow`; otherwise it says deals are switched off. It has little value until groups have added cards.

## What starts running

- Worker jobs: `datafinder.expire_and_purge` (every day)
- A daily job expires unanswered requests after 30 days and drops search text older than 30 days.

## What to watch

- `GET /v1/datafinder/stats` (moderator, counts only)
- Notifications `datafinder.request`, `datafinder.revealed`, `datafinder.declined`
- Worker log `job datafinder.expire_and_purge failed`

## Member questions

**Who can see our data card?**
Searchers see a coarse description only, never the group. Details are shown and searched only if your group turned that on. No data is uploaded.

**Does the group know who is asking?**
Not until they agree. They see your message and at most three research fields.

**Why was my request "declined" or never answered?**
That is all Agora tells a searcher; it does not say why.

**Can a card identify our lab?**
A rare organism or method can. The card form warns about that.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `datafinder.expire_and_purge`.

## Export and deletion

- Export holds searches and requests. Account deletion removes searches, results and requests; cards stay with the group without the author's name.
- The member's data download includes this feature's records even while it is off.

## Limits

- 10 searches and 10 requests a day, 20 cards a day and 50 per group, at most 10 results a search.

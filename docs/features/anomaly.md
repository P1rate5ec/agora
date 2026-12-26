# Anomaly Drawer

Module `anomaly`. Web screens: `/anomaly-drawer`. How to switch features on and watch them: [README](README.md).

## What members get

Members privately log a result they cannot explain. If someone independent logs the same kind of result, both are told and each decides whether to be introduced.

## Who can use it

Members who are people. Accounts younger than 14 days are stored but not matched.

## Settings and keys

- Channel: `AGORA_FEATURE_ANOMALY` or `anomaly` in `release_manifest.json`
- `AGORA_EMBEDDING_MODEL` and `AGORA_ANOMALY_THRESHOLD` (both optional; without a measured model only words are compared)

## What must be on first

- Nothing is required. With `seal` on, each entry's fingerprint also gets a seal.

## What starts running

- Worker jobs: `anomaly.find_matches` (every day)
- The daily comparison job proposes matches and notifies both members (`anomaly.match`).

## What to watch

- Worker log `job anomaly.find_matches ok` or `failed`
- "Jobs" tab on /feature-queues has "Anomaly Drawer: find matches"
- Reported matches in the moderation queue

## Member questions

**Why have I not heard anything?**
Nothing is compared for a random 3 to 7 days, and a match needs someone else to log a similar result. Logging never says whether anything matched.

**Can others read my entry?**
Only you, and your group's members if you shared it with a group (never your private notes). A match shows no content, name or score of the other person.

**What does "Keep my words on this device" do?**
Your browser sends a code for each specific word instead of sentences. It hides the text from a casual reader but is not strong encryption; label, direction, numbers and dates stay readable.

**I said no. Do they find out?**
No. A no, a block, or a deleted entry looks to them like no answer yet.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `anomaly.find_matches`.

## Export and deletion

- Export includes the member's entries and matches. Deleting an entry empties it (a seal, a bare fingerprint, stays); account deletion removes the member's entries and matches.
- The member's data download includes this feature's records even while it is off.

## Limits

- 5 new or rewritten entries a day, 40 a month. A match stays open 60 days; a member gets no new one for 7 days. English word lists; more than half of true pairs are missed in the measured tests.

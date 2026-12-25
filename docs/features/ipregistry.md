# IP registry

Module `ipregistry`. Web screens: `/ip-registry`. How to switch features on and watch them: [README](README.md).

## What members get

Members register a fingerprint of a file or idea (the file stays on their device) with when it existed and who claimed it, and can attach licence terms and co-signed ownership shares. It records claims and never decides who owns something.

## Who can use it

Members who are people; transfers and agreeing to changes need adults. "Public" means any signed-in member.

## Settings and keys

- Channel: `AGORA_FEATURE_IPREGISTRY` or `ipregistry` in `release_manifest.json`
- `AGORA_FLAG_IP_TITLES` = `1` for titles, shares and transfers; records work without it

## What must be on first

- `seal` for the time proof; `governance` (core) takes disputes; `ledger` adds history lines
- A lawyer's review of the licence template texts

## What starts running

- Worker jobs: none.
- No job. Changes that touch others wait for them.

## What to watch

- Notifications `ipregistry.change_proposed`, `ipregistry.cosign_requested`, `ipregistry.contributor_added`
- Disputes opened in governance

## Member questions

**Does registering give me a patent or copyright?**
No. It shows that this content existed at that time and who claimed it.

**Why the warning when I make it public?**
Publishing can end patent rights in many countries, and hiding the page later does not undo it.

**Someone listed me and I disagree.**
Take your own name off with "leave".

**Why can I not delete a title?**
One that others co-signed, received, built on or disputed cannot be deleted.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.

## Export and deletion

- Export includes records, titles and roles. Account deletion removes own records; elsewhere the person shows as "(deleted account)".
- The member's data download includes this feature's records even while it is off.

## Limits

- No DOI, no filing, no employer or university signature. Exports sign the proof, not the page text.

# Signed Skills

Module `signedskills`. Web screens: `/signed-skills`. How to switch features on and watch them: [README](README.md).

## What members get

Verified experts write short instructions for AI assistants, sign them, and Agora countersigns after they pass their tests; groups or members can install them. A signature shows who vouches for a text, not that it is safe.

## Who can use it

Members with works confirmed through ORCID or a confirmed career badge write and endorse; group admins install for a group.

## Settings and keys

- Channel: `AGORA_FEATURE_SIGNEDSKILLS` or `signedskills` in `release_manifest.json`
- `AGORA_SKILL_SIGNING_KEY` (required in production before the channel changes, or the API and worker refuse to start), `AGORA_SKILL_PUBLIC_KEYS` for old keys

## What must be on first

- The manifest keeps it off unless these are on: `agents`.
- `agents` (required by the manifest) with AI set up, to run tests

## What starts running

- Worker jobs: `signedskills.check_signing_key` (every hour)
- An hourly job checks that published skills were signed with a known key.

## What to watch

- `GET /v1/signedskills/key-health` (admin); staff tab "Skills" on /feature-queues
- Log lines `skills: no usable signing key`, `published skills were signed with Agora keys missing from`

## Member questions

**Why can I not publish?**
Every test must pass, the text check must be clean and you must sign with your key.

**Why is an installed skill "paused"?**
Its author is suspended or its signing key is no longer trusted.

**Do skills update by themselves?**
Never; you choose to update.

**My key was stolen.**
Report it compromised: every skill it signed is withdrawn.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `signedskills.check_signing_key`.

## Export and deletion

- Export holds texts, keys, signatures and installs. Deletion removes them; public versions keep a nameless withdrawal notice.
- The member's data download includes this feature's records even while it is off.

## Limits

- 1 to 20 tests per skill, 10 skills per place. The text check is an aid, not proof.

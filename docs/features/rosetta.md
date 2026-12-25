# Blind Spot Report

Module `rosetta`. Web screens: `/rosetta`. How to switch features on and watch them: [README](README.md).

## What members get

Shows a member up to three places where another field solved a problem like theirs under another name, each with a real paper and a person. Nothing is read or sent without two separate agreements.

## Who can use it

Members who are people, with AI turned on and agreement to the outside literature search.

## Settings and keys

- Channel: `AGORA_FEATURE_ROSETTA` or `rosetta` in `release_manifest.json`
- `AGORA_ROSETTA_SEARCH` (`auto`, `openalex`, `fake`), `AGORA_INTEGRATIONS_LIVE`, `AGORA_INTEGRATIONS_CONTACT_EMAIL`, `AGORA_INTEGRATIONS_OPENALEX_API_KEY`

## What must be on first

- `agents` with an AI key; a live literature search

## What starts running

- Worker jobs: none.
- No job. A profile change marks a report stale; it refreshes when next read.

## What to watch

- Log lines `rosetta model call failed`, `rosetta search failed`, `rosetta member lookup failed`

## Member questions

**What leaves Agora?**
Only the search queries, stripped of your name, addresses and links; you can see each one sent.

**Why is there no report?**
Your profile is empty, search is not set up, or nothing matched; the screen says which.

**Can I refresh again?**
Three successful runs a day.

**How do I stop it?**
Withdraw the search agreement or delete the report.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.

## Export and deletion

- Export holds reports, feedback and consents. Account deletion removes them and takes you out of others' reports.
- The member's data download includes this feature's records even while it is off.

## Limits

- The live literature search is unverified; three model calls per report.

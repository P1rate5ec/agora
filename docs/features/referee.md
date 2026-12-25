# Forgetful Referee

Module `referee`. Web screens: `/forgetful-referee`. How to switch features on and watch them: [README](README.md).

## What members get

Two sides each hand a sealed text to a neutral referee that answers a few agreed yes/no questions and is then erased. A verdict is a strong hint, not proof.

## Who can use it

Members who are people; a group's admins act for a group.

## Settings and keys

- Channel: `AGORA_FEATURE_REFEREE` or `referee` in `release_manifest.json`
- `AGORA_REFEREE_RUNNER` (`ground`, `local`, `hosted` or `auto`), `AGORA_REFEREE_ZERO_RETENTION` with `AGORA_LLM_ZERO_RETENTION` for a hosted model
- `AGORA_REFEREE_PROPOSAL_DAYS`, `AGORA_REFEREE_SECRET_DAYS`, `AGORA_REFEREE_COOLDOWN_DAYS` (14, 7, 14)

## What must be on first

- The manifest keeps it off unless these are on: `neutralground`.
- `neutralground` (required by the manifest) and therefore `seal`; a key service for production (docs/security/KEYS_AND_ERASURE.md)

## What starts running

- Worker jobs: `referee.destroy_pending_keys` (every 15 minutes), `referee.expire_due` (every 15 minutes)
- Jobs every 15 minutes expire old checks and retry destroying keys.

## What to watch

- Log lines `referee run failed`, `referee erasure record was not sealed`, `referee secret hash was not sealed`
- Worker log `job referee.destroy_pending_keys failed`, `job referee.expire_due failed`

## Member questions

**Does the other side see my text?**
Never, nor its fingerprint or when you sent it.

**Why "cannot say"?**
The referee could not answer that question safely, or the run failed. The local matcher only answers overlap and similarity questions.

**Is my text deleted?**
After the run, and on every other ending, the key is destroyed and the text removed.

**Why must we wait to try again?**
A cool-down between the same parties stops probing.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `referee.destroy_pending_keys`, `referee.expire_due`.

## Export and deletion

- Export and account deletion go through `export_user_data` and `delete_user_data`; a deleted party ends the check and erases the texts.
- The member's data download includes this feature's records even while it is off.

## Limits

- 1 to 5 questions of at most 200 characters; one open check per pair. A side can try to steer the referee with hidden instructions.

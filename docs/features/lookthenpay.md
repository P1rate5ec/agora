# Look, Then Pay

Module `lookthenpay`. Web screens: `/look-then-pay`. How to switch features on and watch them: [README](README.md).

## What members get

A seller lists a file with claims a machine can check; the buyer pays, a fixed script checks the claims in a sealed room, and the key and payment are released together only if every claim passes. A failed claim refunds the buyer and wipes the file.

## Who can use it

Adults who are people buy and sell. A pass confirms the listed claims only, not rights in the file.

## Settings and keys

- Channel: `AGORA_FEATURE_LOOKTHENPAY` or `lookthenpay` in `release_manifest.json`
- `AGORA_PAYMENTS_ACTIVATED` = `1` (money module) and `AGORA_FLAG_LOOKTHENPAY` = `1`
- `AGORA_LTP_GROUND` (`sealed` in production), `AGORA_LTP_HELD_DIR` (private folder, shared between hosts), `AGORA_LTP_MAX_MB`, `AGORA_NEUTRALGROUND_PROVIDER`

## What must be on first

- The manifest keeps it off unless these are on: `escrow`, `neutralground`.
- It is a money module: forced off until payments are activated.
- `escrow` and `neutralground` (required by the manifest), with `escrow` set up and activated
- A payments lawyer's and the card processor's review

## What starts running

- Worker jobs: `lookthenpay.sweep` (every 15 minutes), `lookthenpay.purge_held` (every hour, also while the feature is off)
- A job every 15 minutes applies the 14-day step limits, reminds, refunds and removes unowned files. Reacts to `escrow.funded` and `escrow.cancelled`.

## What to watch

- Worker log `job lookthenpay.sweep failed`
- The escrow log lines and dead letters (see escrow)

## Member questions

**What if the check fails?**
You are refunded and the file is wiped.

**Can the seller swap the file after the check?**
No. The checked package is the one you download.

**How long can I download?**
30 days after the exchange.

**Can Agora see the file?**
It holds ciphertext, but whoever runs the server could read a file while it is checked.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `lookthenpay.sweep`.
- Purchases in progress stop moving: no time limits, no checks. Finish or cancel them first.

## Export and deletion

- Export holds listings and purchases. Account deletion ends open purchases and removes held files.
- The member's data download includes this feature's records even while it is off.

## Limits

- Files up to 200 MB; 14 days per step, 30 to download. The default check runs inside the API process, not a sealed room.

# Deals (escrow)

Module `escrow`. Web screens: `/escrow`, `/escrow-staff`. How to switch features on and watch them: [README](README.md).

## What members get

Two parties agree a Deal Card with milestones, an arbiter and time limits, and the buyer's money is released as work is delivered and approved. Cards are "payment on acceptance" held by the payment processor in the seller's own account; Bitcoin deals use a 2-of-3 wallet where Agora holds no key.

## Who can use it

Adults who are people for money steps. Buyer, seller and the named arbiter see a deal; everyone else gets "not found".

## Settings and keys

- Channel: `AGORA_FEATURE_ESCROW` or `escrow` in `release_manifest.json`
- `AGORA_PAYMENTS_ACTIVATED` must be `1`, or the module is forced off whatever the channel says
- Cards: `AGORA_ESCROW_CARD_PROVIDER` (`stripe`), `AGORA_ESCROW_STRIPE_SECRET_KEY`, `AGORA_ESCROW_STRIPE_WEBHOOK_SECRET`, `AGORA_ESCROW_CARD_FEE_MODE`
- Bitcoin: `AGORA_ESCROW_CHAIN_PROVIDER` (`bitcoin_core`), `AGORA_ESCROW_BTC_NETWORK` (must be set in production), `AGORA_ESCROW_BTC_RPC_URL`, `AGORA_ESCROW_BTC_RPC_USER`, `AGORA_ESCROW_BTC_RPC_PASSWORD`, `AGORA_ESCROW_BTC_WALLET`, `AGORA_ESCROW_BTC_FEE_ADDRESS`, `AGORA_ESCROW_BTC_FEE_RATE_SAT_VB`, `AGORA_ESCROW_BTC_MIN_CONF`
- `AGORA_PUBLIC_BASE_URL`; `AGORA_FLAG_ESCROW_STABLECOIN` must stay off (no real stablecoin rail exists)

## What must be on first

- It is a money module: forced off until payments are activated.
- Payment activation gate: legal, provider and security sign-off, written approval of the flow by the card processor, and a rehearsed reconciliation (docs/RELEASE.md)
- Staff to handle held payments, disputes and failed payouts

## What starts running

- Worker jobs: `escrow.tick` (every 5 minutes)
- A job every 5 minutes applies time limits: a buyer silent through the review window releases the milestone, a seller who misses the deadline is refunded. Card payouts run as side effects and are retried.

## What to watch

- /escrow-staff and `GET /v1/admin/release` (payment activation)
- Log lines `escrow payout escalated to staff`, `late funding without an amount`, `time-outs of deal %s wait`, `could not follow up Bitcoin payment`
- Side-effect dead letters `escrow.*`; `python -m agora.ops.money_inventory` for stuck or unbalanced money rows

## Member questions

**Does Agora hold my money?**
No. The processor or the Bitcoin wallet does; Agora only controls when a card payout is made, and cannot send money anywhere but to the buyer or the seller.

**The buyer has not answered. When am I paid?**
After the review window on the Deal Card passes, the milestone is released unless its automatic check fails.

**What if we disagree?**
Either side can open a dispute; the named arbiter can pay the seller, refund the buyer or split. You can also agree a division between yourselves.

**Can terms change after signing?**
Until money can arrive. A change clears both signatures and both sign again.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `escrow.tick`.
- Payouts already queued are held, not run and not lost. Do not switch off with funded deals open without a plan for each: the time limits stop running. Run the money inventory first.

## Export and deletion

- Export holds the member's deals. Account deletion is handled by `delete_user_data`; money records are kept for reconciliation.
- The member's data download includes this feature's records even while it is off.

## Limits

- No real money has moved in this code; card and Bitcoin rails were not proven against live providers here. No third arbiter appeal panel yet. Not legal, tax or financial advice.

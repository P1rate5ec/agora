# Wallet and split plans

Module `payments`. Web screens: `/payments`. How to switch features on and watch them: [README](README.md).

## What members get

Groups split recurring costs with monthly shares, sponsors and wallets, paid by card or crypto on the payment partner's page. Agora holds no money: a wallet is a record of funds held by the partner or the group's own store.

## Who can use it

Adults who are people pay; group admins set plans. Group members see their group's statement.

## Settings and keys

- Channel: `AGORA_FEATURE_PAYMENTS` or `payments` in `release_manifest.json`
- `AGORA_PAYMENTS_ACTIVATED` = `1`, or the module is forced off whatever the channel says
- `AGORA_PAYMENTS_CARD_PROVIDER` (`stripe`) with `AGORA_PAYMENTS_STRIPE_SECRET_KEY` and the webhook secret; `AGORA_PAYMENTS_CRYPTO_PROVIDER` (`btcpay`) with the `AGORA_PAYMENTS_BTCPAY_*` settings; `AGORA_PUBLIC_BASE_URL`

## What must be on first

- It is a money module: forced off until payments are activated.
- Payment activation gate: a payments lawyer's confirmation of the structure, provider approval and a security review
- Staff to work held checkouts and failed checks

## What starts running

- Worker jobs: `payments.process_webhook_inbox` (every minute), `payments.reconcile_checkouts` (every 10 minutes), `payments.settle_orders` (every 10 minutes), `payments.run_daily` (every day)
- Jobs process partner webhooks every minute, reconcile checkouts and settle orders every 10 minutes, and run the daily plan work (shares, reminders).

## What to watch

- Staff tab "Payments" on /feature-queues (held checkouts, ledger checks)
- Log lines `payments ledger check FAILED`, `held for staff review`, `dead-lettered after`, `amount differs from checkout`
- Notifications `payments.ledger_check_failed`; `python -m agora.ops.money_inventory`

## Member questions

**Where is my money?**
With Stripe or your group's BTCPay store, not with Agora.

**I paid and the balance has not changed.**
The balance updates when the partner confirms. Use "check" on the payment; reconciliation also runs every 10 minutes.

**Why am I asked for a share?**
A group admin set a split plan; you see exactly what each person pays.

**Can I pay in the phone app?**
No. Payments are on the web only.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `payments.process_webhook_inbox`, `payments.reconcile_checkouts`, `payments.settle_orders`, `payments.run_daily`.
- Queued payment effects are held, not run. Partner webhooks get 404 while off, so do not switch off with open checkouts; run the money inventory first.

## Export and deletion

- Export holds wallets, shares and payments. Account deletion ends what is still asked of the member; payment records stay as accounts.
- The member's data download includes this feature's records even while it is off.

## Limits

- Top-up limit 1,000,000 minor units; 20 checkouts opened an hour. No real money has moved; the card and crypto adapters are not proven against live providers.

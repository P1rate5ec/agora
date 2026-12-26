# payments

Group and user wallets, split plans, monthly contributions, sponsors, and hosted checkouts by card (Stripe)
or crypto (BTCPay Server). **No real money moves in this repo**: the default provider is `FakeProvider`;
the Stripe and BTCPay adapters are written but never configured or called in tests.

## Not custody (read this first)
Agora does **not** hold customer funds. A wallet here is a *ledger record* of funds that are held by:
- the licensed payment partner for cards (Stripe: customer balance / Stripe Connect connected account), or
- the group's **own** BTCPay Server store for crypto (non-custodial for Agora).

The ledger mirrors what the custodian reports (webhooks) so the app can show balances, who has paid and
pay bills. Before any real money moves a payments lawyer must confirm this structure (money transmission,
MiCA, KYC/sanctions duties). See `docs/NEEDS_HUMAN.md`. The UI must say: "Funds are held by Stripe / your
group's BTCPay store, not by Agora."

## Money rules
- Integer minor units only (`amount_minor`), never floats; non-positive / non-integer / bool amounts -> HTTP 400.
- Double-entry: every posting (`payments_transactions`) has entries (`payments_ledger_entries`) summing to 0.
  Accounts: `wallet:<id>`, `external:<provider>`, `spend:<what>`. Append-only; balances = sum of entries.
- Every write needs an idempotency key, unique per operation kind and wallet (`scope` = `<kind>:<wallet id>`, the
  paying wallet for a transfer): the same key on two wallets is two independent operations. Kimi audit C1: within
  its scope a key is replayed only for the IDENTICAL request.
  Each transaction stores a sha256 fingerprint of the whole request (kind, currency, amount, memo, every posted
  line: source and destination accounts, optional `operation`). A replay recomputes it from the stored entries
  (proof money moved for that request) and compares; any difference (other wallet, deal memo, amount, currency,
  spend account, direction, operation) -> `IdempotencyConflict` (HTTP 409 `Conflict`, also a `ValueError`),
  never a silent "already done". Concurrent inserts of one key are resolved the same way (replay or 409).
- `operation="<type>:<id>"` (optional on every write) names the owning operation: at most one transaction per
  (kind, operation), whatever key a retry uses. Checkouts use `checkout:<id>`, pool covers `contribution:<id>`.
  Callers should also namespace keys with their own ids (escrow: deal id).
- Concurrency: a write first `UPDATE`s the wallet's `version` (row lock on Postgres, write lock on SQLite),
  so two concurrent charges cannot both pass the balance check.

## `api.py`
```python
get_or_create_wallet(db, owner_kind, owner_id, currency="USD") -> dict  # {"wallet_id","balance_minor","currency"}; owner_kind group|user|pool
wallet_balance(db, wallet_id) -> int
charge_wallet(db, wallet_id, amount_minor, memo, idempotency_key, operation=None) -> bool   # False if insufficient (nothing recorded)
charge_wallet_result(db, wallet_id, amount_minor, memo, idempotency_key, operation=None) -> dict  # {ok, replayed, transaction_id, entry_ids}: the actual (original, on replay) ledger rows
credit_wallet(db, wallet_id, amount_minor, memo, idempotency_key, source="manual", operation=None) -> None
transfer_between_wallets(db, from_wallet_id, to_wallet_id, amount_minor, memo, idempotency_key, operation=None) -> bool
create_checkout(db, wallet_id, payer_user_id, amount_minor, method="card"|"crypto") -> dict  # {"checkout_id","url","status",...}
pay_once(db, purpose, payer_user_id, amount_minor, currency, description) -> dict   # one-off card payment, see "One-off payments"
order_available(db, purpose, currency) -> dict | None   # {"wallet_id","available_minor"}: paid and not used yet
order_pending(db, purpose, payer_user_id) -> dict | None
refund_order(db, purpose) -> int; close_order_pages(db, purpose) -> None; card_available() -> bool
require_web(client, user_agent=None) -> None   # 403 for the phone app
set_low_balance(db, wallet_id, threshold_minor, grace_days=7) -> None
export_user_data(db, user_id) -> dict
```
`delete_user_data(db, user_id)` ends what is still asked of a deleted person; payment records stay (they are the accounts), links to payment pages go.
`create_checkout` only returns a hosted URL; the wallet is credited when the provider's signed webhook
reports payment (idempotency key `checkout:<id>`). Callers must check membership themselves.
The pay-it-forward pool is `get_or_create_wallet(db, "pool", "pay_it_forward")`.

## Routes (under `/v1/payments`)
"Adult" = `require_adult_human`: an 18+ person, never an AI agent. Someone who may not see a wallet, plan, share or
checkout gets 404, the same as for an id that does not exist.
| Method | Path | What, and who |
|---|---|---|
| GET | `/config` | mode (`simulated`, `test`, `live`, `unavailable`) with the words to show, `paused`, methods, currencies, limits |
| GET | `/me/wallet`, `/groups/{id}/wallet` `?currency=` | one wallet (made on first look): self / group members |
| GET | `/me/wallets`, `/groups/{id}/wallets` | every currency; the group answer adds `can_manage`, `changes_need_vote`, `archived` |
| GET | `/pool` | the pay-it-forward pool's balance: anyone signed in |
| GET | `/wallets/{id}/ledger` | latest entries (kept for older clients) |
| GET | `/wallets/{id}/statement` `?kind&direction&since&until&cursor&limit` | newest first, each entry with the balance after it; totals of the filter; `next_cursor` |
| GET | `/wallets/{id}/statement.csv` | the same filters, oldest first, UTC, cells safe to open in a spreadsheet |
| GET | `/wallets/{id}/topups` | top-ups and their state (below); on the pool only one's own gifts |
| PUT | `/wallets/{id}/low-balance` `{threshold_minor, grace_days}` | adult owner or group admin; 0 turns it off |
| POST | `/wallets/{id}/checkout` `{amount_minor, method}` | adult; own wallet, a wallet of one's group, or the pool |
| GET | `/checkouts/{id}` | the payer: one checkout |
| POST | `/checkouts/{id}/check`, `/checkouts/{id}/cancel` | the payer: ask the partner now (at most every 20 s) / close an unpaid page |
| POST | `/checkouts/{id}/simulate` `{outcome}` | dev/test only, stand-in provider only: the practice payment page |
| GET/POST | `/groups/{id}/plans` | members / adult group admin (or a proposal) |
| POST | `/groups/{id}/plans/preview` | members (18+, a person): exactly what each person would pay; stores nothing |
| PATCH/DELETE | `/plans/{id}` | adult group admin (or a proposal): change, pause (`active: false`), resume / cancel for good |
| GET | `/groups/{id}/contributions` `?period=YYYY-MM` | members: who has paid |
| GET | `/me/contributions` | my open shares in every group |
| POST | `/groups/{id}/contributions/open` | adult group admin: ask for this month's shares now (once per plan and month) |
| POST | `/contributions/{id}/checkout` `{method}` | adult: the member, or any member as sponsor; pressing twice reuses the open page |
| POST | `/contributions/{id}/pay-from-wallet` | adult: pay it from one's own wallet |
| POST | `/contributions/{id}/waive` | adult group admin |
| POST | `/contributions/{id}/cover-from-pool` | adult group admin: 202, only ASKS the pool; staff decide |
| POST | `/webhooks/{fake,stripe,btcpay}` | provider (signature verified over the raw body) |
| GET | `/admin/webhooks` `?status=` | admin: the webhook inbox (dead letters by default) |
| POST | `/admin/webhooks/{id}/retry`, `/admin/webhooks/{id}/resolve` `{action, note}` | admin: read it again / `credit_reported` (a payment of a different amount) or `dismiss`; for a refund that failed `retry` or `paid_by_hand` (each row lists its `choices`) |
| GET, POST | `/admin/pool-requests`, `/admin/pool-requests/{contribution_id}/decide` `{approve, note}` | admin who is not in that group |
| GET | `/admin/ledger-check` | admin: does every posting balance, does every top-up match the ledger |

Staff routes are for people who are admins, and each look and decision goes to the staff audit log.

**Who sees a wallet (`access.py`):** its owner; a group's members; a deal's pool wallet (`escrow_deal:<id>`) only that
deal's parties (asked through `escrow.api.deal_card`); every other pool wallet only admins who are people, logged.

**Top-up states:** `waiting`, `paid`, `not_completed`, `refunded`, `partly_refunded`, `disputed`, `under_review` (held for
staff). Who paid is shown to the payer, and for shares of a plan; any other group top-up is "a member".

**Files:** `router.py` (wallets, checkouts, webhooks), `plan_routes.py`, `staff_routes.py`, `schemas.py`, `access.py`;
`ledger.py` (postings), `statement.py`, `integrity.py`; `checkout.py`, `returns.py` (refunds, chargebacks), `refundfail.py`, `inbox.py`,
`reconcile.py`, `staffwork.py`; `plans.py` (who pays what), `splits.py` (monthly shares), `lifecycle.py`; `currencies.py`.

### Chargebacks and refunds (`returns.py`)
A dispute debits the wallet when the partner takes the money (`chargeback`) and credits it when a dispute is won. Refunds
and chargebacks together never take more than the top-up. The money may already be spent, so a wallet CAN go below zero
this way (never by spending); nothing can be paid from it until it is topped up. A share paid with that money opens again.
Stripe must send: `checkout.session.completed`, `checkout.session.async_payment_succeeded`,
`checkout.session.async_payment_failed`, `checkout.session.expired`, `charge.refunded`, `charge.dispute.created`,
`charge.dispute.funds_withdrawn`, `charge.dispute.funds_reinstated`, `charge.dispute.closed`, `refund.failed`,
`refund.updated`, `charge.refund.updated`.

A refund the partner accepted and later could not deliver (`refundfail.py`) is held in the webhook inbox as `refund_failed`:
the payer and staff are told, and a person sends it again or records that the money was returned by hand. A second
delivery of the message never closes it.

### Webhook inbox (Kimi audit C5, `inbox.py`)
A verified webhook is written to `payments_webhook_inbox` (unique per provider + event id) and COMMITTED before it
is processed. Answers: 200 once applied / ignored / held / dead-lettered; **503** while it cannot be applied yet (checkout
not committed yet, refund before payment, processing error), so the provider retries too. Pending rows are
retried by the checkout's own commit (side effect `payments.reconcile_checkout`), by redeliveries and by the
worker job `payments.process_webhook_inbox` (every minute); after 3 days (Stripe's retry window) they become
`dead`, listed for staff. Underpayment/overpayment, wrong currency and refunds larger than the top-up are `held`
at once for staff review (nothing posted, answered 200 `held_for_review`). Duplicate, late and out-of-order
events apply once: a late "paid" after a refund does nothing; "paid" after "expired" still credits.
Refund events carry the CUMULATIVE refunded amount (Stripe `amount_refunded`): `payments_checkouts.refunded_minor`
keeps what was debited so far, each event debits only the increase (key/operation `refund:{checkout}:{cumulative}`),
duplicates and late smaller totals debit nothing, the checkout stays `paid` until fully refunded, and a total above
the top-up is held for staff. Card top-ups (`POST /wallets/{id}/checkout`) go to the caller's own/group wallets or the
pay-it-forward pool only, never into deal escrow wallets or `escrow_fees`.

### Provider reconciliation (Kimi audit C5, `reconcile.py`)
The inbox never loses an event that reached Agora. For a webhook the provider NEVER delivered, the worker job
`payments.reconcile_checkouts` (every 10 minutes) asks the provider about each checkout still `pending` after 15
minutes and younger than 4 days (`PaymentProvider.retrieve_checkout`: Stripe `GET /v1/checkout/sessions/{id}`,
BTCPay `GET .../invoices/{id}`; mocked-HTTP tests only, never run against a real account). A "paid" or "expired"
answer is stored as an inbox row (`event_id = reconcile:<checkout>:<kind>`, `raw_type = reconcile`) and applied
through the same idempotent path as a webhook, so a late real webhook posts nothing twice and an amount or
currency that differs is `held` for staff. A provider error affects only that checkout and is retried on a later run.
- **Fair and bounded:** at most 100 checkouts per run, never-checked first, then the longest-waiting
  (`payments_checkouts.reconciled_at`, stamped and committed before the provider call). Two workers never ask about the
  same checkout from the same list.
- **Money that already went back:** a paid Stripe session stays "paid" after a refund, so its payment intent's latest
  charge is read in the same call. `amount_refunded` (cumulative, partial refunds included) is debited right after the
  credit, as an inbox row `reconcile:<checkout>:refunded`: the same end state as both webhooks. A dispute that is not
  `won`/`warning_closed` is held (`disputed`); a missing or unreadable charge is held (`refund_state_unknown`).
  A BTCPay invoice stays `Settled` after a refund, so the store's pull payments are searched for it and a refunded
  invoice is held (`refunded_at_provider`, no automatic amount: it may be in another currency or unclaimed). The BTCPay
  API key needs `btcpay.store.canmanagepullpayments` for this; without it every repaired invoice is held.
- **Staff retry** of a held reconciliation asks the provider again and settles on the new answer. While one is held as
  disputed or refunded, a late "paid" webhook is held too.

### Stand-in provider (DEF-002)
`/webhooks/fake` answers 404 outside dev/test. Outside dev/test the stand-in also never signs with the public
test secret: an unguessable per-process secret replaces it (unless `AGORA_PAYMENTS_FAKE_WEBHOOK_SECRET` is set to
a private value of 32+ characters), so a "paid" event for it cannot be forged.

Plan changes go to a governance vote when the group's charter
money rule (`governance.api.charter_rules(db, group_id)["money"]`) mentions a vote/agreement/consent: the route
calls `governance.api.propose(db, group_id, user_id, "payments_split_plan", payload, title)` and returns
202 `{"status":"proposed","proposal_id"}`. `handlers.py` registers the `payments_split_plan` action with
`governance.api.register_action`, which applies the change when the vote passes. Without the governance module,
group admins decide directly. Note: governance's default ("standard") rules say spending needs a vote, so by
default plan changes are voted on.

## One-off payments (`orders.py`)
Paying an exact price for one thing without keeping a balance. `purpose` is `"<module>:<id>"`; each purpose has its own
transit wallet (pool `order:<purpose>`), which nobody can top up or spend from by hand. `pay_once` opens the page (asking
again finds the same one). The confirmed payment credits the transit wallet once and `payments.order_paid` is published
after commit, possibly more than once: the seller module charges `wallet_id` with its own key and delivers, or calls
`refund_order`. Refunds go to the card, always the whole payment, and debit the ledger when the partner accepted them. The
job `payments.settle_orders` (10 minutes) offers unused money again and sends it back after 24 hours; a refund that got
stuck is asked for again once a day. Disputed payments are left to the card network. Stripe's refund call is
tested against recorded requests only.

## Phone app (`webonly.py`)
Routes that open a payment page answer 403 to the phone app (`X-Agora-Client: ios|android|mobile`, or its User-Agent).

## Events
Published: `payments.wallet_low`, `payments.wallet_grace_expired` (both `{wallet_id, owner_kind, owner_id}`,
each once per low episode), `payments.topup_paid` `{wallet_id, checkout_id, amount_minor, payer_user_id}`,
`payments.order_paid` `{purpose, wallet_id, checkout_id, payer_user_id, amount_minor}`,
`payments.order_disputed` (a one-off payment was contested with the card issuer, or that ended; the seller module acts),
plus `notify` reminders (`payments.contribution_due`, `payments.wallet_low`, `payments.share_sponsored`).
Also published: `payments.pool_requested` `{contribution_id, group_id}`. Notices also cover refunds, disputes, waived shares,
the pool's answer and a plan that lost a payer.
Consumed: `group.member_left` (open shares are no longer asked for, admins hear when a plan is not covered),
`group.archived` (plans pause, open shares end), `user.deleted`. Governance calls our `payments_split_plan` action.

## Splits
`single` (one payer), `equal` (all human members), `custom` (`shares_bps` summing to 10000). Largest-remainder rounding:
shares always sum to the exact monthly amount; ties go to the lower user id. AI agents never pay.
- A plan opens once per month. Someone who joins pays from the next month; terms changed now count from the next month.
- When someone leaves a `custom` or `single` plan nobody else pays more: the plan reports `uncovered_minor` until it is changed.
- At most 3 reminders per share, 5 days apart; none for paused, cancelled or archived. Nobody is charged automatically.
- Pausing never needs a valid split, so a plan whose payer left can always be stopped. At most 20 plans per group.

## Jobs
Every minute `payments.process_webhook_inbox`; every 10 minutes `payments.reconcile_checkouts` and `payments.settle_orders`; daily
`service.run_daily` (low balances, monthly shares, reminders, then the ledger check, which logs an error with ids and counts only and tells the human admins).

## Kill switch and limits
While payments are paused no checkout, top-up or spend starts; reading works and verified webhooks are still applied. A top-up
is at least about half a dollar (`currencies.min_topup`) and at most `MAX_TOPUP_MINOR`; 20 open checkouts per person and hour.

## Providers (`providers/`)
`PaymentProvider` protocol: `create_checkout`, `parse_webhook` (verify + normalise), `refund`, `payout`.
- `FakeProvider` (default): in-memory, HMAC-signed fake webhooks.
- `StripeProvider`: Checkout Sessions, `Stripe-Signature` verification (tested with a test secret), refunds,
  Connect transfers for payouts. Uses httpx; never called in tests.
- `BTCPayProvider`: Greenfield API invoices, `BTCPay-Sig` HMAC verification (tested), refunds, payouts.
`AGORA_PAYMENTS_BTCPAY_TEST_MODE=true` says that the store runs on a test network: every money screen then says so.
Enabled only by `AGORA_PAYMENTS_CARD_PROVIDER=stripe` / `AGORA_PAYMENTS_CRYPTO_PROVIDER=btcpay` plus keys.
**Run live (phase 1C, `scripts/live_money.sh`, no real money or accounts):**
- `BTCPayProvider` against a real BTCPay Server 2.4.7 + NBXplorer on a regtest Bitcoin Core node with a
  watch-only store: invoice created through `api.create_checkout`, paid on regtest, BTCPay's own
  `InvoiceSettled` webhook received, its `BTCPay-Sig` verified by the adapter, posted to `/webhooks/btcpay`,
  wallet credited once (replay ignored). The refund (`/invoices/{id}/refund`) and store payout (`/payouts`,
  `payoutMethodId=BTC-CHAIN`) calls are accepted by the server; both only create claims (pull payment /
  payout awaiting approval) because the store is watch-only. Event names `InvoiceSettled` confirmed.
- `StripeProvider` request shapes (Checkout Session, Refund, Transfer) accepted by stripe-mock (Stripe's
  OpenAPI-driven mock). Not run against Stripe itself.
Still needed: a real BTCPay server per group (or hosted), Stripe account and approval, lawyer sign-off on group
wallets (COMPLIANCE.md Q5), and a human decision on paying VPS bills (`payout`).

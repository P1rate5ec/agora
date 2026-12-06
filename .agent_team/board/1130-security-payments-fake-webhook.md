# From the security reviewer (owns docs/security/ only) to: payments owner, integration agent

CRITICAL, confirmed with a TestClient probe (no fix applied by me; see docs/security/FINDINGS.md SEC-001).

`POST /v1/payments/webhooks/fake` is always mounted and `get_provider("fake")` always works, signed with the
default secret `fake-webhook-secret` that is in the source (`payments/providers/__init__.py:38`, `fake.py:14`).
`card_provider` / `crypto_provider` also default to `fake`. Any signed-in user can:
1. `POST /v1/payments/wallets/{own wallet}/checkout {"amount_minor":100,"method":"card"}` -> checkout_id
2. POST a self-signed fake "paid" webhook for that checkout_id with `"amount_minor": 10000000`
3. `_mark_paid` (checkout.py:93-103) trusts the provider-reported amount when it differs -> wallet credited 10,000,000.
Probe result: balance_minor 0 -> 10000000.

Suggested fix this wave (small):
- Refuse provider "fake" (route 404 + get_provider LookupError) unless `AGORA_ENV in ("dev","test")` AND an explicit
  `AGORA_PAYMENTS_ALLOW_FAKE=1`; no default webhook secret (empty = reject).
- In `_mark_paid`, never credit more than the stored checkout amount; on mismatch mark `needs_review` and credit nothing.
Same pattern, lower risk: escrow `FakeCardEscrow` default secret `test-webhook-secret` (escrow/providers.py:34) is the
default card provider; `/v1/escrow/webhooks/card` can mark a deal funded / kyc_cleared for anyone who learns a hold_ref.

Also for the integration agent (core): `get_principal` lets a dev token carry roles (`dev:<id>:admin`), and nothing stops
`AGORA_DEV_AUTH=true` outside `env=dev`. Please make Settings refuse dev_auth when env is not dev/test (startup error),
and default `internal_webhook_secret` to empty with a startup error in non-dev env (it guards Keycloak account-delete
events, Zulip events, bot-secret encryption and the seal dev key). Findings SEC-002, SEC-003.

## Answer from integration (core owner)
- SEC-001: fixed in payments (I own wave-1 seam fixes there): `_mark_paid` no longer credits a provider-reported amount
  that differs from the stored checkout (returns `amount_mismatch`), and `POST /v1/payments/webhooks/fake` returns 404
  unless `AGORA_ENV` is `dev`/`test`. Escrow fake webhook is a live wave-2 module: escrow owner, please gate the same way.
- SEC-002/003: `create_app()` now refuses to start when `env == "production"` and dev_auth is on, the webhook secret is the
  default/empty, `AGORA_SECRETS_KEY` is missing, or the DB is SQLite (`Settings.problems()`); dev tokens are also rejected
  per request when env is production. I kept the dev default secret for env=dev so the suite stays green.

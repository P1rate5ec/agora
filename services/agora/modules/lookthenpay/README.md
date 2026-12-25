# lookthenpay (Look, Then Pay)

A seller lists a file (a dataset or a model) with claims a machine can check. A buyer asks for it, the seller hands
over the encrypted file and its key, the buyer pays by card, a fixed script checks the claims in a sealed room, and on
a pass the key and the payment are released **together**. If a claim fails the buyer is refunded and the file is wiped.
Card "payment on acceptance" only: Agora never holds the money.

**Feature flag:** `AGORA_FLAG_LOOKTHENPAY=1` (off by default: every route answers 404 `feature not enabled`).
**What it is not.** A pass confirms the listed claims only, not rights in the file or anything the claims do not say.

## Files
`claims.py` kinds of claim, validation, plain-language text. `check_job.py` the fixed script (standard library only;
runs alone in the sealed room). `checker.py` / `sealed.py` where it runs. `listings.py` listings. `service.py` a
purchase up to the exchange. `delivery.py` handing over the file. `endings.py` cancel, refund, time limits, account deletion. `held.py` the encrypted file on
disk. `views.py` what the two sides see.

## Flow
| State | What is true | Next |
|---|---|---|
| `awaiting_deposit` | the buyer asked; the terms are copied from the listing and no longer change | seller: `deposit`, `file` pieces, `file/finish` |
| `deposited` | the file is held and **proven to open to the listed checksum**; the deal exists, the seller has signed | buyer: `fund`, then either side: `check` |
| `exchanged` | every claim passed; key and payment released in one step | buyer: `file`, `key`, `received` (30 days) |
| `exchange_failed` | the claims passed, the payment could not be released; neither moved | `check` again, or `abandon` |
| `refunded` / `cancelled` / `expired` | a claim failed or a side stopped after paying / before paying / time ran out | the file is gone |

- **The buyer gets what was checked.** The package is accepted only if the sealed key opens it to exactly the listed
  SHA-256. The check opens that same package and the buyer downloads that same package.
- **Neither side can go around the check.** The key's seal belongs to the purchase (`key_owner`), not to a member.
- **Time limits:** 14 days for each step (a reminder 5 days before), 30 days to download; `sweep` refunds or closes.
- **The file on disk** is AES-256-GCM ciphertext only (`AGORA_LTP_HELD_DIR`, up to `AGORA_LTP_MAX_MB`, 200 at most). It is
  removed in every ending, when an account is deleted, and by `sweep` when no purchase owns it. With several API or
  worker hosts the folder must be on storage they share.
- The default folder is in the computer's shared temporary directory: a link or somebody else's folder waiting there is refused, and
  it is opened to this user only. Set `AGORA_LTP_HELD_DIR` to a private folder on a real server.
- The script limits its own CPU and memory, a row to 8 MiB and 10,000 cells, reads tables as a stream, never follows links or archives, and writes only
  `{claim id: true|false}`. Anything else counts as every claim failing.
  A claim about a column whose name appears twice fails, an object with the same name twice is unreadable, and a formula in the
  first line counts. Binary file types are judged by their first bytes only, and the claim says so.

## Routes (`/v1/lookthenpay`)
| Route | Who |
|---|---|
| `GET /claims` | any: claim kinds, file types, currencies, price limit |
| `GET /listings?q=&kind=&mine=&sort=new\|price_low\|price_high&cursor=&limit=` | any: `{items, next_cursor}`; blocked sellers hidden |
| `POST /listings`, `GET\|PATCH\|DELETE /listings/{id}` | seller edits; delete only while nobody has asked |
| `POST /listings/{id}/withdraw`, `/relist`, `/report` | seller, seller, others |
| `POST /listings/{id}/purchase {revision?}` | buyer; 409 if the listing changed since that revision; a second tap returns the same purchase |
| `GET /purchases?role=&listing_id=&cursor=`, `GET /purchases/{id}` | the two sides (others: 404) |
| `POST /purchases/{id}/deposit {key_b64, arbiter_id?}` | seller; 32-byte key |
| `POST /purchases/{id}/file?offset=N` (raw), `/file/finish` | seller; pieces of at most `upload.chunk_bytes` |
| `POST /purchases/{id}/artifact` (raw) | seller; the plain file in one request, for small files and scripts |
| `POST /purchases/{id}/fund` | buyer |
| `POST /purchases/{id}/check`, `/abandon` | either side |
| `GET /purchases/{id}/file`, `/key`; `POST /purchases/{id}/received` | buyer, after the exchange |

A purchase carries `money` (none, waiting, held, sending, paid_out, refunded, disputed, stopped), `turn`, `next`
(hand_over, wait_for_file, pay, wait_for_payment, check, wait_for_decision, retry, download, done), `can_stop`,
`history` and `expires_at`, so every app can say what happens next.

## api.py
`create_listing(...)`, `purchase_status(db, purchase_id)`, `run_check(db, purchase_id)`, `sweep(db, now=None)`,
`export_user_data(db, user_id)`, `delete_user_data(db, user_id)`, `PERIODIC_JOBS` (`lookthenpay.sweep`, 15 min;
`lookthenpay.purge_held`, hourly: only removes files and keys whose time is over, touches no money and no other feature).

## Events
Publishes `lookthenpay.listed|requested|deposited|exchanged|exchange_failed|refunded|cancelled|expired`. Consumes
`user.deleted`, `escrow.funded`, `escrow.cancelled`. Notifications `lookthenpay.*` carry `{purchase_id}` only.

## Where the check runs
`AGORA_LTP_GROUND=sealed` (or `AGORA_NEUTRALGROUND_PROVIDER=container`) selects `sealed.SealedGround`
(`neutralground.api.sealed_job`: read-only input, no network, non-root). The default runs the same script in-process.
The operator of the host can still read a file while it is being checked (no confidential computing).

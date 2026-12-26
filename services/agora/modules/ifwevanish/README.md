# ifwevanish: If We Vanish

A group (or one member) deposits encrypted material, such as code, model weights and instructions. Named recipients
receive it if the group disappears. People check in with one tap; if nobody does, a waiting period runs, and then the
release agents decide. No money is held.

**Feature flag:** `AGORA_FLAG_IFWEVANISH=1` (off by default). **Legal review needed** before launch: the deposit
agreement, what counts as disappearing, the arbiter's mandate, and what recipients may do with the material. While the
flag is off the routes answer 404 and the clock stands still. Needs `seal`; split keys also need `vault`.

## Who holds the key (`mode`)
- `threshold` (default on the screen). The depositor's browser encrypts the material (AES-256-GCM), splits the key
  (Shamir, k of n) and wraps each piece to one agent's vault key. Same functions as the vault's recovery contacts
  (`web/src/lib/crypto/recovery.ts`, `vault/recovery_protocol.py`), so no cryptography of its own. When a release is
  due, an agent unwraps their piece in the browser and wraps it again to each recipient, after comparing an 8-digit
  code by voice. The recipient's browser combines k pieces. The server stores wrapped pieces only and cannot open the
  deposit alone.
- `server`. The key is sealed by Agora and given out only after a release. Deposits from before split keys are all of
  this kind. Agora could technically open them, and the screen says so.

What the split does not cover: k agents who act together can open it (choose people who do not depend on each other);
the server hands out public keys, which is why people compare codes; the browser code itself comes from Agora.

## What is not promised
That a copy stored elsewhere still exists, that the material runs, that a reported reason was judged correctly, or
that recipients may lawfully use it. `record_verification` lets another module note a test run.

## Life of a deposit
`active` → `release_pending` (waiting period) → `releasable` (agents decide) → `released`; or `cancelled`.
- **Opened by** a missed check-in (the clock), a report from an agent or recipient (`dissolution`), or a report from
  the arbiter (`breach`).
- **Stopped by** any human member of the group checking in, at any point before the release itself. A breach is ended
  by the arbiter; the group can answer it, and it lapses after 90 days without a decision.
- **Released** when k agents agreed. With a split key each of them must have passed a piece to the same recipient.
- **While a process is open** nothing else can change: no new version, recipient, agent or cancellation.
- **Cancelling** takes 7 days, any admin can stop it, and the key is destroyed at the end.
- **A new version** has its own key, replaces the old one, and counts as a check-in.

## The clock (`watch.py`, hourly job)
1. No step without a warning that was stored for at least one of the depositor's people, 3 days earlier. Reminders go
   out 14, 7, 3, 1 and 0 days before a check-in is due, and 7, 3 and 1 before the waiting period ends.
2. After a gap of more than a day (stopped worker, flag off, clock jump) it warns again and waits 3 days.
3. Each deposit is locked and handled on its own.
4. If Agora itself banned everyone who could check in, their silence does not count.

It also watches whether a release would still work (`health`: `ok`, `thin`, `broken`) and tells the admins once when
that changes: agents who left, closed accounts, changed vault keys, no recipients.

## Rules about people
Agents, recipients and the arbiter must be adult connections of whoever names them. Agents and the arbiter are outside
the group. Fewer than k recipients may also be agents. AI agents cannot check in. Agents get their key piece only when
a release is due. Everyone named can step down.

## Routes (`/v1/ifwevanish`)
- `GET|POST /deposits` (paged list; `client_ref` makes a repeated POST harmless), `GET|PATCH /deposits/{id}`
- `GET /people?group_id=`, `GET /people/keys?user_ids=a,b`: who may be named, and their vault keys
- `GET|POST /deposits/{id}/versions`, `PUT .../agents`, `GET .../owner-key` (uploader only, to split the key again)
- `POST .../beneficiaries`, `DELETE .../beneficiaries/{user_id}`
- `POST .../heartbeat`, `POST .../cancel`, `POST .../cancel/stop`
- `POST .../accept`, `POST .../leave {role}`
- `POST .../dissolution`, `POST .../breach`, `.../breach/answer`, `.../breach/withdraw`
- `GET .../my-share`, `POST .../approve-release {shares}`, `POST .../approve-release/withdraw` (agents)
- `GET .../key`, `GET .../copy` (recipients, after the release)

Agora keeps the encrypted copy up to about 600 KB; a larger one is stored by the depositor, who gives its address.

## api.py
`deposit_status(db, id)` (no permission check) · `check_heartbeats(db, now=None)` (job) ·
`record_verification(db, id, ok, source)` · `export_user_data(db, user_id)` · `delete_user_data(db, user_id)` ·
`on_switched_on(db, off_since, now)` (worker, after the feature was off: counts as a check-in, waiting periods start again)

When an account is deleted its name is taken out everywhere. A group's deposit stays with the group; a personal
deposit keeps its clock, because the depositor going away is the case it was made for.

## Events
Publishes `ifwevanish.deposited|release_pending|challenge_upheld|releasable|released|cancelled`. Consumes `user.deleted`.

## Tests
`services/tests/ifwevanish/`. `test_races.py` needs Postgres (`AGORA_TEST_DATABASE_URL`). Web:
`web/src/components/collab/if-we-vanish/`.

Live walk with real members: `web/e2e/collab/if-we-vanish.live.mjs` (days pass and other modules act through `jump.py` beside it).

# grantshelf: The Grant Shelf

Lend real grant applications privately: encrypted on the lender's device, view-only, watermarked, expiring, revocable, logged.
**Ships OFF**: channel `off` in the release manifest (requires `vault`) and `AGORA_FLAG_GRANTSHELF=1` is also needed (routes
return 404 `{"detail": "feature not enabled"}` otherwise). Funders' confidentiality terms vary, so a legal review comes first.

## How it works
- The encryption is the vault's `agora-vault/v1` protocol and key registry (see `../vault/README.md`). The server stores
  ciphertext, wrapped keys and a salted commitment, which is time-stamped with `vault.api.seal_commitment`. An unsalted hash is refused.
- **Lender**: describes an application (funder, scheme, year, field, outcome, optional score band), ticks the redaction checklist and
  uploads one or more parts (`full_text`, `aims_page`, `reviewer_summary`). Replacing or removing a part ends its loans.
- **Borrower**: searches descriptions only, asks for one part, optionally with a message.
- **Approval**: `GET /loans/{id}/borrower-key` gives the key and its fingerprint. The lender's client computes the fingerprint itself,
  shows it, wraps the part's key to it and posts the envelope with `recipient_fingerprint` and `doc_sha256`. A key that is no longer
  current, or a part that was replaced meanwhile, is a 409. A key changed in the last 72 h needs `acknowledge_key_change`.
- **Reading**: the borrower accepts the terms, then the content opens until expiry (1 hour to 30 days). Every opening re-checks
  status, expiry and both accounts. Each loan has its own `watermark_id`.
- **After**: the borrower can return the loan or send one short private thank-you; the lender can end it at any time.
- States: `requested`, `approved`, `declined`, `cancelled`, `returned`, `revoked`, `expired`. The wrapped key is erased when a loan ends.

## Who learns what
- Search shows the description and which parts are offered. It never says who lends it, to whom, how often, or which audience was
  chosen. The lender may opt in to showing their pen name (`show_lender: "pen_name"`). Funder + scheme + year + outcome can
  still identify someone in a small field, and the web says so before publishing.
- The lender sees the borrower's pen name and badges (if any) and the fields and career stage their profile shows to that member.
  Never the account id or name. A borrower without a pen name is "a member". The key fingerprint is the same one the borrower's
  connections see, so a lender who is also a connection could recognise it.
- Because the borrower may be unknown to the lender, nobody can compare the fingerprint in person: the key is vouched for by Agora only.
- Audience per application: `everyone`, `connections`, `field`, `career_stage`. Checked in search and when asking.
- **Blocks have no visible effect.** Anything that appears or disappears when you block or unblock a person (a search result,
  a loan, a field on the borrower's card) would tell you that this person is the lender or the borrower. So search, waiting
  requests and running loans stay as they are; a lender ends a loan on the shelf itself. The one effect is silent: a request
  from somebody the lender has blocked is `held` for good. The lender never sees it, the borrower sees "requested". What the
  lender sees of the borrower's profile is a copy from when they asked. Ending a *connection* does not end a loan either, but an
  application lent to `connections` only does leave the search, which somebody watching for it can notice.
- Limits: 5 loan requests, 40 new applications and 100 uploads a day; 100 MB of ciphertext per lender. View-only and the watermark discourage copying; they cannot prevent it.

## Routes (under /v1/grantshelf; human members for every change)
- `GET /redaction-checklist` (checklist, terms, notice, `max_content_bytes`); `GET /stats?days=` (admin, counts only)
- `POST /applications`, `GET /applications/mine`, `PATCH|DELETE /applications/{id}`
- `PUT|GET|DELETE /applications/{id}/docs/{part}` (lender; `GET ?content=false` skips the ciphertext)
- `GET /search?funder&scheme&field&year`; `POST /applications/{id}/loans {part, message}`; `GET /loans/incoming|mine`
- Lender: `GET /loans/{id}/borrower-key`, `POST /loans/{id}/approve|decline|revoke`, `GET /loans/{id}/access-log`
- Borrower: `POST /loans/{id}/accept-terms|return|thanks`, `GET /loans/{id}/content`

## api.py
`export_user_data(db, user_id)`, `delete_user_data(db, user_id)` (applications, parts, loans and logs), `outcomes(db, days)` (counts).

## Events and notifications
Publishes `grantshelf.requested`. Consumes `user.deleted`. Job `grantshelf.forget_expired_keys` (hourly) erases the wrapped
keys of loans that ran out, also while the feature is off; the export leaves them out from the first minute. Notifications:
`grantshelf.request`, `.approved`, `.declined`, `.ended`, `.thanks`; they never contain the message, the thank-you or a name.

## Not done
"Lend one, borrow three" credit rule. One vault key per member across devices (inherited from vault).

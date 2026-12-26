# ideamarket (Idea Market)

Good, novel, specific ideas are matched to builders. The originator gets, by default, a credit plus 5% of net
revenue for 5 years (optional cap). Flow: seal -> teaser -> prior art + expert scores -> match -> both humans sign the
Idea Agreement -> reveal -> optional overlap check -> Deal Card (escrow).

**Legal caveats (also returned as `notice` in responses).** Ideas alone are generally not legally protectable. The
seal proves what was written and when; it is not a patent. The Idea Agreement (`terms.py`) is a template that no
lawyer has reviewed; revenue-share enforceability and the securities position are open (docs/NEEDS_HUMAN.md).
Nothing here is legal advice. **No equity in v1**: terms that mention equity, shares, stock, options, warrants,
convertibles or securities are rejected with 400. Agora never holds funds.

**Flag.** `AGORA_FLAG_IDEAMARKET=1` turns on the matching/payment half (`/interest`, `/matches/*`); default OFF
(those routes answer 404 "feature not enabled"). Ideas, teasers, prior art and scores are always on. List and
detail responses carry `matching_enabled`.

**Invariant.** `full_text` is stored encrypted (`agora.core.crypto`) and leaves the module only through
`service.read_full_text`: the owner, or a builder whose match is `signed` (both `require_human` signatures).
**Private first.** A new idea has status `private`: only its originator knows it exists (lists, search, ids, the similarity
hint and invitations all leave it out). Anything that puts words in public (`publish`, `reopen` after a withdrawal, editing
the title, teaser, fields or note of a public idea) answers 409 with a neutral note about patents (`terms.PUBLIC_WARNING`)
until the request says `acknowledge_disclosure: true`.
**No hash to guess on.** The sealed value (`sha256` in responses, "sealed fingerprint" in the agreement) is
`service.sealed_value(text, secret_code)`, a blinded seal with a random code per idea (`salt_enc`, encrypted at rest). The code is
returned with the text (`secret_code`) and nowhere else, so a signed builder can check that the text is the one named in the
agreement, and nobody else can test a guess. Ideas from before the code show no fingerprint to anyone but their originator.
Teaser cards, match objects, events, notifications, the escrow Deal Card and the prior-art client never carry it.
AI agents never receive a revealed idea. Each builder read is logged (`ideamarket_reveals`, event `ideamarket.idea_revealed`).

## Steps
| Step | Who | What holds |
|---|---|---|
| seal | originator | text encrypted at rest, blinded fingerprint sealed, private; `leak.copied` stops a teaser, title, field or note that repeats the text unless the originator confirms |
| publish | originator | the public part only, after the note about patents |
| score | people in one of the idea's fields | not the originator, not a builder on it; scores belong to one `version` of the teaser; the originator reads the notes without names |
| match | builder offers, or originator invites | `invited -> proposed -> accepted -> signed`; ends as `declined`, `withdrawn` or `expired` (30 days without a move) |
| terms | either side until both signed | every change writes a new agreement and voids the signatures |
| sign | both | the signer sends the hash of the text they read; the stored text is what was signed |
| reveal | the signed builder | also after the originator withdraws the idea |
| overlap check | builder, optional, once | only after both signed |
| pay | either opens the Deal Card | the one-off amount in the signed terms; proposed at once so nobody can edit it |

Terms: `{revenue_share_pct=5 (0..25), years=5 (1..20), cap_minor?, credit=true, credit_share_pct? (1..100), amount_minor?
(up to 10,000.00), currency=USD|EUR|GBP, note?}`.

## Routes (`/v1/ideamarket`)
| Route | Who |
|---|---|
| `POST /ideas {title, teaser, full_text, fields[], terms?, confirm_public_overlap?, publish?, acknowledge_disclosure?}` | adult; private unless `publish`; 409 when the public part repeats the sealed text |
| `POST /leak-check {public, full_text}` | human: `{copied}`; nothing is stored |
| `GET /ideas?q=&field=&for_me=&mine=&sort=new\|score&cursor=&limit=` | any: `{items:[card], next_cursor, notice, matching_enabled}` |
| `GET /ideas/{id}` | any: card + `full_text` (null unless allowed), `my_score`, `can_score`, `score_block` |
| `POST /ideas/{id}/publish {acknowledge_disclosure}` | originator, adult; 409 without the acknowledgement or when already public |
| `PATCH /ideas/{id}`, `POST /ideas/{id}/withdraw`, `/reopen {acknowledge_disclosure?}` | originator (public part and terms; the sealed text never changes) |
| `POST /ideas/{id}/prior-art` | originator |
| `POST\|DELETE /ideas/{id}/scores`; `GET /ideas/{id}/scores`; `GET /scores/mine` | scorer; originator; scorer |
| `POST /ideas/{id}/report {reason, details?}` | others |
| `GET /ideas/{id}/builders`, `POST /ideas/{id}/invite {user_id}` | originator, flag |
| `POST /ideas/{id}/interest {pitch}` | builder, flag (accepts an invitation when there is one) |
| `GET /matches?idea_id=`, `GET /matches/{mid}` | the two sides (others: 404), flag |
| `POST /matches/{mid}/accept`, `/decline` | originator, flag |
| `POST /matches/{mid}/withdraw` | builder, flag |
| `POST /matches/{mid}/terms {terms}`, `/sign {agreement_sha256}` | either side, flag |
| `POST /matches/{mid}/overlap {existing_work}` | builder after signing, flag |
| `POST /matches/{mid}/deal` | either side after signing, flag; 409 when no payment was agreed; `deal_id` null while payments are off |

Match object: `{id, status, idea_id, idea (card), owner_id, builder_id, role, pitch, terms, terms_by_me, agreement,
agreement_sha256, owner_signed, builder_signed, can_read_full_text, overlap_check, overlap, overlap_available, deal_id,
deal_state, payments_available, expires_at, reads (originator: how often it was opened), created_at, notice}`.

## api.py
- `is_enabled() -> bool`
- `teaser_card(db, idea_id) -> dict | None`
- `scores(db, idea_id) -> dict`
- `has_signed_agreement(db, idea_id, builder_id) -> bool`
- `full_text_for(db, idea_id, viewer_id) -> str | None` (same rule as the route; logs the reveal)
- `expire_matches(db, now=None) -> dict` (also in `PERIODIC_JOBS`, hourly)
- `export_user_data(db, user_id) -> dict`, `delete_user_data(db, user_id) -> None`

## Events
Published: `ideamarket.idea_sealed {idea_id, owner_id, seal_id}`, `ideamarket.interest {match_id, idea_id, builder_id}`,
`ideamarket.agreement_signed {match_id, idea_id, owner_id, builder_id, agreement_sha256}`,
`ideamarket.idea_revealed {idea_id, match_id, viewer_id}`, `ideamarket.deal_created {match_id, deal_id}`; `notify` to the parties.
Consumed: `user.deleted` (ideas blanked and withdrawn, scores dropped, open matches ended).

## Other modules used (lazy, all optional)
`seal.api.seal_hash` (hash only; falls back to a random `seal_id = "local:..."`), `moderation.api`
(`check_text`, `is_blocked`, `blocked_ids`), `matching.api.fields_of`, `referee.api.run_check` (answers only
are stored), `escrow.api.create_deal`, `propose`, `deal_status`, `matching.api.search_people`, `account.api.is_adult`.
With `escrow` off, a one-off payment cannot be offered (the screen says so) and terms already stored still go through; with
`seal` off, ideas are kept with a local fingerprint (`sealing.py`).

## Stubbed / unverified
- Prior art: `priorart.LocalPriorArtClient` compares the public title + teaser with other Agora teasers using the
  local embedder. No external source (OpenAlex, patents) is wired; `priorart.set_client` takes a real client. It is a
  similarity hint, not a prior-art search.
- Referee overlap check: tested with a fake referee only, never against the real `referee` module or a real runner.
- Deal Card: tested against the real escrow module up to a proposed deal, and opening a new one after a cancel. The
  revenue share itself is not computed, tracked or enforced by any code: it exists only as text in the agreement.
- Signing is a timestamp per human on a hashed template, not a qualified e-signature.
- `ipregistry` is not called (no licence record is written).
- `leak.copied` finds copied wording, not a teaser that gives the idea away in other words.

## Overlap check timing (decided by the founder, 2026-12-05)
The Forgetful Referee overlap check runs **only after both sides have signed** the Idea Agreement, through
`POST /matches/{mid}/overlap {existing_work}` (builder, human, once per match; 409 before signing). `existing_work` sent to
`/interest` is accepted but ignored, so a builder cannot probe a sealed idea by guessing before signing.

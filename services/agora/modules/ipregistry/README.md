# ipregistry: who made what, when, and on which terms (Trail / Title / Terms)

A member registers a file or an idea; the file never leaves their device, only its SHA-256 does. The fingerprint is
sealed (`seal.api`), so the record shows that this exact content existed at that time and who claimed it.
**It records claims. It never decides who owns something**: `statement` travels with every answer and export.

- **Records** (`service.py`, always on with the module): one page per item. Kinds `idea | dataset | code | result`.
- **Titles** (`titles.py`, behind `AGORA_FLAG_IP_TITLES=1`): a page with owner shares that the listed people co-sign.
  Kinds `dataset | model | code | analysis`.
- **Terms** (`terms.py`, `licensing.py`): one-tap licences. Attaching again makes a new version; terms stay with the
  item when a share moves. The texts are templates and summaries, not legal advice.
- **Trail** (`trail.py`): seals, ledger lines, vault timestamps and page events of one item in time order.

## Rules
- **Visibility** `private | group | public`. Public means any signed-in member. Going public answers 409 with the
  warning text unless `acknowledge_disclosure` is `true` (no answer is not a yes): publishing can end patent rights in many
  countries, and hiding the page later does not undo it. The same yes is needed for new words on something that is already
  public (title, description, custom terms) and from every other owner who agrees to publish (`/changes/{id}/agree`).
- **The timeline cannot be backdated.** A ledger line stands at the moment Agora wrote it down; the day its author stated is
  only `ref.stated_date`. A source the viewer may not open is not named in the history. Outsiders see the terms in force, not older ones.
- **Being listed is a claim, not a fact.** Contributors and owners with an account get asked; until they confirm, only
  the people on the page see their name (state `waiting`). People without an account are `named`. Anyone can take
  their own name off (`/leave`). Banned or blocking people cannot be listed.
- **Changes that touch others wait for them** (`changes.py`): transfers need the receiver; new owner shares, new terms
  and going public need every other owner who co-signed. One no declines; a change made on an old page is `outdated`.
  Shares are basis points that always total 10,000. Transfers are 18+.
- **Versions**: a new file adds a version with its own seal. On a title it clears the co-signatures.
- **Disputes**: people on the title dispute it (status `disputed`, via `governance.api`), and only they or the outcome
  close it. Outsiders of a public title send an objection, which informs the people on it and changes no status.
- **Outsiders of a public page** never see group, seal, deal, dispute, vault, consent or evidence references, the
  group's ledger lines, unconfirmed names, or the fingerprint of an *idea* (it may be guessable).
- **Foreign ids are not permissions**: cited vault entries must be the creator's own, and ledger lines appear only to
  viewers in the ledger's group.
- A title others rely on (co-signed, transferred, built upon, disputed) cannot be deleted.

## Routes (/v1/ipregistry)
`GET /settings` what is switched on, kinds, licences, warning and statement texts.
Records: `POST|GET /records`, `GET /records/shared`, `GET /public?q&kind&license&limit&offset`, `GET /groups/{id}`,
`GET|PATCH|DELETE /records/{id}`, `POST /records/{id}/versions|confirm|leave`, `PATCH /records/{id}/visibility`,
`GET /records/{id}/export` (owner and contributors: record, proof, earlier proofs).
Titles (flag): `GET /licences`, `POST|GET /titles`, `GET /titles/public?q&kind&limit&offset`, `GET /groups/{id}/titles`,
`GET|PATCH|DELETE /titles/{id}`, `POST /titles/{id}/versions|cosign|leave|dispute|dispute/withdraw|objections`,
`POST /titles/{id}/derived-from`, `DELETE /titles/{id}/derived-from/{edge_id}`, `GET|POST /titles/{id}/terms`,
`POST /titles/{id}/transfers` (adult), `POST /titles/{id}/owners`, `GET /titles/{id}/changes|history`, `GET /changes`,
`POST /changes/{id}/agree {acknowledge_disclosure?}` (adult), `POST /changes/{id}/refuse`, `GET /items/{id}/trail`, `GET /items/{id}/trail/export`.

## api.py (works without the title flag)
`register`, `get_record` (also takes a title id and answers in the same shape, `is_title`), `records_for_hash`,
`export_bundle`, `create_title`, `get_title`, `cosign_title`, `dispute_title`, `add_derived_from`, `provenance`,
`attach_terms`, `active_terms`, `record_transfer(db, item_id, from_owner, to_owner, deal_id, terms_id, share_bps=None)` (escrow, once a
deal completes; `share_bps` moves exactly that part of the giver's share, None the whole share, and shares always add up to
100%; repeated calls for one deal do nothing; a plain record is marked as licensed to the buyer; refused
while disputed), `terms_conflicts`, `trail_for`, `export_trail`, `licence_properties`, `normalize_use`,
`export_user_data`, `delete_user_data`; constants `STATEMENT`, `TITLE_STATEMENT`, `LICENCE_CATALOGUE`.
Unknown ids and bad input raise `ValueError`, missing rights `PermissionError`.

## Tables and events
`ipregistry_records|titles|edges|terms|events` plus `ipregistry_people` (who is listed where, for fast lists),
`ipregistry_versions` and `ipregistry_changes`.
Publishes `ipregistry.registered`, `ipregistry.title_created`, `ipregistry.transferred`. Consumes `user.deleted` (own
records go; elsewhere the person becomes "(deleted account)" and shares stay truthful) and
`governance.dispute_resolved`.

## Not done
No extra signature for universities or employers, no DOI, no filing of any kind. Exports carry the seal service's
signature on the proof, not on the page text.

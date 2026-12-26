# cleantitle: is this item usable for that purpose, going by what was declared?

Walks what a title says it was built from and compares each source's licence with an intended use.
**It reports what was declared. It cannot detect undeclared training data or false declarations.** Every report says so,
and that it is not legal advice and does not decide ownership. Flag: `AGORA_FLAG_CLEANTITLE=1`; `api.check` always works.

## How it works (`service.py`, wording in `findings.py`)
Breadth-first over `ipregistry.api.provenance`, cycle-safe, 8 levels, at most 500 items. Each finding has a `code`, a
`severity` (`conflict`, `warning`, `info`), a plain `message`, a `next_step`, evidence `links`, and the `upstream` item.
- conflicts: `research_only`, `non_commercial`, `field_of_use`, `no_derivatives`, `expired`, `disputed_upstream`,
  `missing_licence` (commercial use or redistribution)
- warnings: `share_alike`, `unknown_properties`, `missing_consent_record`, `unverified_upstream_claim`,
  `unknown_external_source`, `depth_limit_reached`, `missing_licence_research`
- info: `attribution`
- about the item itself: `item_disputed`, `item_unconfirmed`, `own_terms_missing`, `nothing_declared`, and
  `upstream_missing`, `node_limit_reached` for gaps in the walk

The worst severity gives the status: `conflicts`, `warnings` or `clean` (clean = nothing found in what was declared).
The report is hashed and sealed. Items the viewer cannot open show as private, without their name or id. Evidence addresses appear only for
people who see them on the item's own page.

**Out of date**: a report remembers the versions, terms, sources and disputes it was based on (`basis`). When any of
them changes, `out_of_date` is true and `out_of_date_reasons` says why. The report itself never changes.

## Routes (/v1/cleantitle)
- `POST /check` {item_id, purpose: research|commercial|redistribution, field?, on?, derivative?} (60 an hour)
- `GET /reports?limit&offset` my checks; `GET /reports/{id}`; `DELETE /reports/{id}` (mine, not attached to a deal)
- `GET /items/{id}/reports`; `GET /deals/{id}/reports` (the deal's parties)
- `POST /reports/{id}/attach` {deal_id} (adult; my report, my deal, not while out of date)

## api.py
`check(db, item_id, intended_use, actor_id=None, deal_id=None)` (LookupError for an unknown title; the caller checks
access), `get_report`, `reports_for_deal` (each with `out_of_date`), `export_user_data`, `delete_user_data`, `STATEMENT`.

## Events
Publishes `cleantitle.checked` and `cleantitle.report_attached`. Consumes `user.deleted`: the person's own reports go;
those attached to a deal stay for the other side without the requester.

## Not done
Consent records and evidence links are shown, not verified.

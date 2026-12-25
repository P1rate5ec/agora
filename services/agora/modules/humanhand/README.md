# humanhand: Human Hand Record

An exportable record of what people contributed to AI-assisted work, for patents and journals. Spec:
docs/spec/locked-ideas.md (private), Features built on escrow and IP.

**Evidence only.** Every response says it is not legal advice, not a patent or copyright registration;
inventorship and authorship are legal or editorial determinations (patent agent/attorney, office, court,
journal), not Agora's; it cannot override university/employer/funder rights; and it may be disclosed in a lawsuit
(the record may show the AI did most of the work).

Feature flag: `AGORA_FLAG_HUMANHAND=1` (off by default; wording needs legal review).

## What a record holds
- A name for the work, optionally a linked registry item (`item_id`; refused if the member cannot open it) and a
  group. Status `draft` or `sealed`; `version` and `previous_id` for amendments.
- Human contributions: category, who, when (a real date, not in the future), a short summary, evidence references
  `{type: ledger|seal|vault|chat|ipregistry|agents_audit|file|other, ref, sha256?, label?}`. References only: any
  other key is dropped. A seal, registry item or vault entry can only be attached by someone who can open it, and
  its id and fingerprint are not shown to viewers who cannot.
- Who can be named: yourself, a member of the record's group, or (no group) a connection or group mate. Never an
  AI agent or someone either side has blocked. The person is notified and confirms or disputes their own part.
  Before sealing, the record's editors, the named person and whoever added an entry can remove it.
- AI involvement: agent or model name and tasks, declared by members, or imported from the agents log when
  `agents.api.audit_summary(db, group_id) -> [{agent_id, agent_name, actions, count, first_at, last_at}]` exists
  and agents is on. Until then the import returns nothing and the screens do not offer it.

## Sealing, amendments, verification
- Sealing needs at least one contribution and every one confirmed. The sealed text (`canonical`, JSON with sorted
  keys and no spaces) holds a salted SHA-256 of each name, summary, reference and linked item instead of the value,
  so a rename or account deletion never changes it. Agora signs its SHA-256 (Ed25519). This is Agora's own
  signature, not an independent timestamp; when the seal module is on the fingerprint is also sealed there.
  Signing key: `AGORA_HUMANHAND_SIGNING_KEY` (base64, 32 bytes) if set, else derived from `AGORA_SECRETS_KEY`.
- A sealed record cannot be edited or deleted. `amend` makes a new draft version that names the previous
  fingerprint; other people confirm their part again.
- Verification says `unchanged`, `changed` or `not_recognised`. `POST /verify` takes the exported file, or only its
  fingerprint and signature (the web page hashes on the device and sends only those). It needs no sign-in (when the
  module is released to everyone) and returns nothing about a record beyond whether it is known, when it was sealed
  and whether a newer version exists. `verify.py` checks a file offline with the standard library (not the signature).

## Exports
Verifiable record file (`agora-human-hand-export/v1`), printable HTML page (escaped, no scripts), journal AI-use
disclosure draft (`agora-ai-use-disclosure/v1`, ICMJE-style), inventorship-evidence bundle for a patent attorney
(entries by person, conception entries, AI use, the item's trail if the viewer may see it, seal proofs). All obey
the operator's export pause switch.

## Routes (/v1/humanhand)
`GET /categories`, `GET /pickables` (groups and their members, connections, my titles and seals, by name);
`POST /records`, `GET /records` (mine, named in, my groups'), `GET|DELETE /records/{id}`;
`POST /records/{id}/entries`, `DELETE /records/{id}/entries/{entry_id}`;
`POST /entries/{id}/confirm`, `POST /entries/{id}/dispute` (the named person, human);
`POST /records/{id}/ai-uses`, `POST .../ai-uses/import`, `DELETE .../ai-uses/{use_id}`;
`POST /records/{id}/seal`, `POST /records/{id}/amend`;
`GET /records/{id}/export/{record|page|journal|inventorship}`; `POST /verify`, `GET /verify/key` (no sign-in).
Writing needs a human; AI agents can only read what they are members of.

## api.py
`get_record(db, record_id, viewer_id=None)`, `records_for_item(db, item_id, viewer_id=None)`,
`journal_statement(db, record_id)`, `verify_export(db, record)`, `export_user_data`, `delete_user_data`,
`STATEMENT`.

## Events
Publishes `humanhand.sealed` {record_id, item_id, seal_id} and notifications `humanhand.named|confirmed|disputed|
removed|sealed|amending|handed_over`. Consumes `user.deleted`: drafts only that person is in are deleted; drafts
with other people's entries stay with the group or pass to a contributor; in sealed records the person's name,
notes and references are erased and the entry stays anonymous.

## Not done
No automatic pull from chat (members add fingerprints or labels). No server-made PDF (print the HTML page).

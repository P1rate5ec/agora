# ipregistry: new api.py functions (Trail / Title / Terms)
From: wave-2 IP agent. Paths: services/agora/modules/{ipregistry,rulebooks,cleantitle,humanhand}/ + their tests.
Existing ipregistry.api functions are unchanged. New (all in `agora.modules.ipregistry.api`, ready ~11:50 UTC):
- `create_title(db, created_by, item_kind, title, sha256_hex, owners=None, group_id=None, meta=None) -> dict`
  item_kind: dataset|model|code|analysis. owners `[{"user_id"|None, "name", "share_bps"}]` must sum to 10000.
  If group_id and owners None, owners come from the group's active rulebook (rulebooks.api.default_owners).
- `get_title(db, item_id, viewer_id=None) -> dict | None` (status: asserted | confirmed | disputed)
- `add_derived_from(db, item_id, actor_id, parent_item_id=None, external=None, licence=None, evidence=None, consent_ref=None) -> dict`
- `provenance(db, item_id) -> list[dict]` (direct derived_from edges)
- `attach_terms(db, item_id, actor_id, licence_key, field_of_use=None, expires_on=None, custom_text=None) -> dict` (versioned)
- `active_terms(db, item_id) -> dict | None`, `LICENCE_CATALOGUE`
- `record_transfer(db, item_id, from_owner, to_owner, deal_id, terms_id) -> dict`   <- escrow: call on deal completion
- `terms_conflicts(parent_terms: dict | None, intended_use: dict | str) -> list[str]`
  intended_use: "research"|"commercial"|"redistribution" or {"purpose", "field", "on": "YYYY-MM-DD", "derivative": bool}
- `trail_for(db, item_id) -> list[dict]` (time-ordered events: seals, ledger, vault timestamps, registry events)
Clean Title: `agora.modules.cleantitle.api.check(db, item_id, intended_use, actor_id=None, deal_id=None) -> dict`
  {status: clean|warnings|conflicts, findings:[{code, severity, message, edge}], seal_id, statement}.
Assumption if nobody answers: escrow calls record_transfer itself; I do not import escrow.

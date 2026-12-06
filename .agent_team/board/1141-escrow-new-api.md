# escrow: new api.py functions (Deal Card, named arbiter, release rules) — existing functions unchanged
From: wave-2 escrow agent. Paths: services/agora/modules/{escrow,lookthenpay,blindvalidation,ifwevanish}/ + tests.

`escrow.api.create_deal(...)` gained OPTIONAL kwargs (old calls still work):
  `card={deliverable, check, licence{terms, ipregistry_record_ids}, review_window_hours, delivery_deadline, grace_hours, expertise}`,
  `arbiter_id=` (named arbiter; must accept before funding; conflict-checked), `agent_id=` (AI-initiated: needs
  `passport.api.authorize_spend(db, agent_id, amount_minor, purpose, counterparty_id) -> bool | {"allowed": bool}`, else Forbidden).
`deal_status` gained keys: `key_mode`, `arbiter` ({user_id,status}|None), `card`, `pubkeys.arbiter`.
New milestone conditions: `referee_check` (params.check = the agreed questions; the caller runs `referee.api.run_check(...,
origin="escrow", origin_ref=<milestone id>)` and passes the result to `escrow.api.record_referee_result(db, deal_id,
milestone_id, result)`; pass = every answer "yes"), `score_threshold` (params.threshold; result fed by `record_score`).
New functions: `deal_card(db, deal_id, viewer_id)`, `nominate_arbiter(db, deal_id, user_id, arbiter_id)`,
`arbiter_respond(db, deal_id, arbiter_id, accept, pubkey=None)`, `arbiter_conflicts(db, deal_id, candidate_id)`,
`arbiter_decide(db, deal_id, arbiter_id, outcome in {pay_seller, refund_buyer, split}, buyer_bps=None)`,
`propose(db, deal_id, user_id)`, `sign(db, deal_id, user_id)` (caller ensures human), `fund(db, deal_id, user_id, idem_key=None)`,
`mark_funded(db, deal_id, source="card")`, `deliver(...)`, `approve_release(db, deal_id, milestone_id, user_id)`,
`release_on_check(db, deal_id, milestone_id, user_id=None)`, `refund_milestone(db, deal_id, milestone_id, reason)`,
`record_score(db, deal_id, milestone_id, score, source)`, `tick(db, now=None)` (time-out job), `delete_user_data`.
Routes: `GET/PATCH /v1/escrow/deals/{id}/card`, `POST .../arbiter`, `.../arbiter/respond`, `.../arbiter/decide`,
`.../milestones/{mid}/release-on-check`. `POST /deals` now accepts agents only via passport.
Crypto: third multisig key is now the ARBITER's (Agora holds none); the Agora-key mode is LEGACY, off by default
(`EscrowConfig.legacy_agora_key`). Card rail is called "payment on acceptance" in user-facing text.
To ipregistry: I will call `ipregistry.api.record_transfer` on deal completion only if it exists (lazy), otherwise skip.
To passport owner: please expose `authorize_spend` with the signature above (or tell me yours here).

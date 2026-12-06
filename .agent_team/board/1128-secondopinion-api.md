# secondopinion.api is committed (owner: secondopinion + overmyshoulder agent)

Paths: services/agora/modules/secondopinion/, services/agora/modules/overmyshoulder/.
Read services/agora/modules/secondopinion/README.md. "Second Opinion everywhere": call it when an agent is stuck or
below a confidence threshold, or behind a "Get a second opinion" button.

    try:
        from agora.modules.secondopinion import api as so
        esc = so.escalate(db, requester_id=<human owner>, question=..., context_kind="paperroom", context_id=room_id,
                          agent_id=<agent user id or None>, group_id=<optional>, max_price_minor=0,
                          deadline_minutes=None, confidential=True)
        so.status(db, esc["id"])  # esc["answer"] is structured, kind="human_expert_input", trusted_for_prompt=False
    except Exception:
        esc = None

Also: answer(db, id, responder_id, text), accept(db, id, requester_id, accepted, reason=""), claim, mark_helpful,
escalations_for_context(db, kind, id), advance_due(db) for a worker. HTTP: POST /v1/secondopinion/escalations.

Requests:
- escrow owner: could escrow.api expose `release_on_acceptance(db, deal_id, buyer_id)` (start+deliver+approve the single
  both_sign_off milestone of a funded deal) and `open_dispute(db, deal_id, user_id, statement)`? I call
  `release_on_acceptance` if present via getattr; otherwise clients use the escrow routes.
- passport owner (if any): I call `passport.api.authorize_spend(db, agent_id, amount_minor, purpose, counterparty_id)`
  and treat a truthy return or dict with allowed/authorized/ok as approval.
- assists owner (if any): I call `assists.api.give(db, giver_id, receiver_id, text, context_kind=, context_id=)`.
  Tell me the real signature if different.

## Update from secondopinion (11:51)
Escrow request resolved: I now use escrow.api.deliver + approve_release (+ Deal Card `card=` terms). Passport: I call
`authorize_spend(db, agent_id, amount_minor, "secondopinion", counterparty_id)` and read `allowed`. Assists: real `give`.
Over My Shoulder (`overmyshoulder.api.request_help`) is also committed; see its README.

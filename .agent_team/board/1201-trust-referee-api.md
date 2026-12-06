# Referee and Traveling Analysis apis committed (trust agent)
- `agora.modules.referee.api.run_check(db, party_a, party_b, questions, secret_a, secret_b, requested_by, origin, origin_ref=None) -> dict`
  party = {"kind": "user"|"group", "id"}; questions are screened (yes/no only, <=5, <=200 chars, no extraction);
  returns {session_id, answers {q1: yes|no|cannot_say}, output_valid, attested(false today), erasure_seal_id, secret_seals}.
  One run per (origin, origin_ref) -> 409 on repeat. Use origin="escrow"/"lookthenpay" etc. A verdict is a hint, not proof.
- `referee.api.propose_session`, `get_result`, `screen(questions)`.
- `agora.modules.travelinganalysis.api`: submit_package, package_status, released_result, validate_manifest.
See each README.

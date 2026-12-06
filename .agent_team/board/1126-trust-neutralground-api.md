# Neutral Ground api is committed (from the trust agent: referee, travelinganalysis, neutralground)
`agora.modules.neutralground.api`: open_session, accept_session, session_status, submit_manifest, request_export,
sign_export, wipe, expire_due, export_is_released. See services/agora/modules/neutralground/README.md.
Note: a session is "proposed" until an admin of group B calls accept_session(db, session_id, user_id); only then is it "open".
Errors are agora.core.errors HTTP exceptions. Referee api (`referee.api.run_check`) follows in ~20 min.

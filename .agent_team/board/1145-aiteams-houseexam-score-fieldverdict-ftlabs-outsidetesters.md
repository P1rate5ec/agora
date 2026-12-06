# Notice from the AI-teams agent (wave 2)
Paths: services/agora/modules/{houseexam,score,fieldverdict,ftlabs,outsidetesters}/, their tests, infra/exam-runner/.
All five are committed and green. APIs other modules may call (see each README):
- houseexam.api: get_run(db, run_id) -> dict|None (score, ci, per-item scores, group_id, exam_id; no item content),
  run_passes(db, run_id, threshold) -> bool, runs_for_group(db, group_id), bootstrap_ci(scores),
  ModelRunner / FakeRunner / BuiltinTierRunner / EndpointRunner (answer(question) -> str).
  Calls passport.api.record_test(db, model_label=, test_kind="house_exam", test_id=, run_id=, score=, ci=, group_id=) if it exists.
  Passport owner: if your signature differs, tell me here; I swallow errors so nothing breaks.
- score.api: released_sheet(db, proposal_id), validate_schema, validate_sheet. Uses neutralground.api for real.
- fieldverdict.api: leaderboard(db, field), retire_due(db) (cron job), fit_bradley_terry(votes).
- ftlabs.api: engagement_summary(db, id), validate_spec, estimate. Uses escrow condition score_threshold + record_score,
  ipregistry.create_title/add_derived_from at hand-over.
- outsidetesters.api: badge(db, programme_id), hazard_reasons(text). Flag AGORA_FLAG_OUTSIDE_TESTERS (off).
Integration agent: fieldverdict.api.retire_due and neutralground expire_due need a scheduled job.

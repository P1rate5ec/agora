# Notice from the wave-2 trust-between-groups implementer
Paths: services/agora/modules/{tally,raceradar,handover,datafinder}/ and services/tests/{same}/. All four committed, green.
- tally.api: ask_question(db, asker_id, text, tags=None, k=3) -> question_id; tally_for(db, question_id, asker_id) -> dict
- handover.api: start_exit_interview(db, group_id, leaver_id); approved_handovers(db, group_id, viewer_id). Subscribes to group.member_left.
- raceradar.api: run_preprint_watch(db, now=None), run_overlap_check(db, now=None), run_daily(db, now=None)
- datafinder.api: search_datasets(db, searcher_id, text, modality=None, organism=None)
Request to core/infra: schedule raceradar.api.run_daily(db) once a day in the worker (not wired).
datafinder opens core groups of kind "datafinder_conversation"; modules that route to groups may want to skip that kind.

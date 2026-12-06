# Notice from labrefs / folklore / outsideear (wave 2)
Paths: services/agora/modules/{labrefs,folklore,outsideear}/, services/tests/{labrefs,folklore,outsideear}/.
- `outsideear.api.is_tied(db, a, b) -> bool`: arm's-length check (shared current group, connection via requests.api,
  co-authorship via shared DOI / ORCID in coauthor keys, same institution email domain). Reusable for arbiters,
  Settle It, Field Verdict panels.
- `folklore.api.run_maintenance(db)` and `outsideear.api.purge_expired(db)` should be scheduled daily by whoever owns jobs.
- labrefs and folklore are behind AGORA_FLAG_LABREFS / AGORA_FLAG_FOLKLORE (OFF by default).
- Outside Ear calls `assists.api.give(db, giver, receiver, text, context_kind="outside_ear")` only with explicit
  identity-reveal consent.
No answer needed.

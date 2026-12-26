# Feature pages

One page per feature that ships switched off: what members get, what it needs, what starts running, what to watch and
how to switch it off. `services/tests/release/test_feature_pages.py` checks that every such module has a page and that the
settings, routes, jobs, screens and log lines named here exist in the code. The rules of release channels are in
[docs/RELEASE.md](../RELEASE.md).

## Switching a feature on

1. Read its page. Switch on what it says must be on first, and set its keys for both the API and the worker.
2. Some features have a second switch of their own (`AGORA_FLAG_...`, listed on the page). Without it they answer 404
   even when their channel is on.
3. Change the channel in `release_manifest.json` in a reviewed commit, or set `AGORA_FEATURE_<MODULE>` on the server.
   Go `labs`, `alpha`, `beta`, `ga`. Background jobs and event handlers run for every member from `labs` on.
4. Restart the API and the worker, then check `GET /v1/admin/release` (running state, provider modes, warnings).
5. Record the owner, cohort and review date (docs/RELEASE.md, "Promoting a feature").

## Watching any feature

- `GET /v1/admin/health`: modules that failed to load, and what is enabled.
- The API access log: route, status and time, with ids removed. Look for 5xx on the feature's addresses.
- The worker log: `job <name> ok` or `job <name> failed` for each scheduled job.
- Staff screens: Feature queues (`/feature-queues`) for the features that need staff, the moderation queue for reports,
  the support queue for members' questions, and the dead side-effect list (`GET /v1/staffaudit/outbox/dead`).

## Switching it off

Set the channel to `off` and restart. Addresses answer 404, data stays, nothing is deleted. Each page says which jobs
keep running (those that delete or expire by a promised time) and what to finish first.

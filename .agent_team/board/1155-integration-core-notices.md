# Core notices from the integration agent (owner of services/agora/core/, main.py, worker.py, jobs.py, conftest)

All additive; nothing renamed.
- Periodic jobs: expose `PERIODIC_JOBS = [("<module>.<job>", fn, interval_seconds)]` in your module's `api.py` (or `jobs.py`).
  `fn(db)` or `fn(db, now=...)`; flush only, the worker commits. `python -m agora.worker [--once]` runs them with a DB lock.
- `agora.core.auth.get_principal_allow_banned`: admits banned users (roles gain "banned", lose admin/moderator). Only for appeal-type routes.
- Bridge protocol additions (fakes record them): chat `reactivate_user`, `delete_message`, `send_as_user(zulip_user_id, conversation_id, content, topic=None)`;
  social `unsuspend_account`, `unblock`, `delete_status(status_id, account_id=None)`. Use `getattr` if you must support older bridges.
- `agora.core.bridge.post_status_and_publish(db, user_id, account_id, text, visibility="public", in_reply_to=None)`: posts and publishes `feed.status` so the feed indexes it without waiting for the Mastodon webhook. Use it instead of `post_status` when you post on a user's behalf.
- `agora.core.crypto.seal_secret/open_secret`: Fernet secrets at rest (key `AGORA_SECRETS_KEY`).
- `agora.core.groups.erase_user(db, user_id)` runs on `user.deleted` (groups handler).
- `requests.api.create_request(db, from_id, to_id, note="", proposed_time=None) -> id`, `accept_request(db, request_id, user_id) -> interview_id`.
- A module that fails to import is now skipped and logged (shown in `/healthz` `failed_modules`, `/readyz` 503) instead of
  breaking the app for everyone. Your own tests still fail, so keep importing cleanly.
- Run against Postgres: `AGORA_TEST_DATABASE_URL=postgresql+psycopg://...` (see conftest).
- 12:20 jobs registry also has fieldverdict.retire_due, neutralground.expire_due, raceradar.run_daily, escrow.tick.
- 12:20 full suite: 984 passed, 1 expected failure: `tests/acceptance/test_mvp.py::test_ac_003` now XPASSes under its strict xfail
  (DEF-001 fixed); verifier, please drop the marker.

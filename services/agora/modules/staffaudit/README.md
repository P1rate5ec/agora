# staffaudit

Staff access audit (OPSEC P1-7). Every admin/moderator route that reads or changes a specific member's data writes
a row in `staffaudit_access` in the same transaction (if the row cannot be written, the staff action fails too).
Members see accesses to their own data; the public sees monthly counts. Routes that would show member private content
must go through break-glass (reason, and with `AGORA_STAFF_TWO_PERSON=1` a second staff approval).
Policy and design decisions: `docs/security/STAFF_ACCESS.md`.

## Tables
- `staffaudit_access`: staff_user_id, role (admin|moderator|staff), action (`<module>.<verb>`), subject_user_ids, resource_type/id, reason, break_glass_id, at. Append-only (no update/delete route).
- `staffaudit_subjects`: (access_id, subject_user_id) index so a member's entries can be listed.
- `staffaudit_launch_counts`: anonymous figures of the Launch page, see below.
- `staffaudit_breakglass`: requester, action, subjects, resource, reason, status (pending|approved|denied), approver, expires_at, used.

## Routes (under /v1/staffaudit)
- `GET /me` (human): accesses to my data: at, staff **role**, action, resource_type, reason_given, break_glass. Not the staff identity, not the reason text. Entries about evidence kept for a serious report appear once it has expired (moderation README).
- `GET /transparency` (public): total, counts by month and action, break-glass counts by month and status. No ids.
- `GET /log` (admin): full log with staff ids and reasons; reading it is itself logged.
- `GET /outbox/dead` (counts) and `GET /outbox/dead/items?kind=` (ids, tries, error class; no payload or key), `POST /outbox/dead/{id}/replay`, `GET /safety-checks` (admin).
- `api.staff_human` / `api.admin_human`: the dependencies for staff routes of every module (role plus a person, never an AI agent). `tests/staffaudit/test_staff_route_guard.py` fails on a staff route without them.
- `POST /break-glass` (human moderator/admin): request access {action, subject_user_ids, resource_type, resource_id, reason>=10}.
- `GET /break-glass` (human staff): pending, unexpired requests made by others.
- `POST /break-glass/{id}/approve|deny` (human staff, not the requester, before expiry). Approval valid AGORA_STAFF_BREAK_GLASS_TTL_MINUTES (default 15, max 60).

## Staff alerts (`alerts.py`, job `staffaudit.alerts`, every minute)
Tells staff that reports, appeals, support tickets or privacy requests arrived: an in-app notice to admins and to people who
took a staff action in the last 30 days, and an e-mail to `AGORA_STAFF_ALERT_EMAILS` (comma separated, empty = none). Counts
and links only, never a name or content. The first item after a quiet time is told at once; what follows is collected for
`AGORA_STAFF_ALERT_BATCH_MINUTES` (30) into one message;
reports for a minor's safety, self-harm or violence are not held. Reminders: privacy requests near or past `due_by`, reports
open longer than `AGORA_STAFF_REPORT_OVERDUE_HOURS` (48). State: `staffaudit_alert_state`. The moderator role lives in the
identity provider, not in this database, which is why recent staff actions stand in for it.

## Launch figures (`launch.py`, `launch_view.py`, `launch_routes.py`; web: Operations > Launch)
Shows staff whether the closed alpha works, without following anybody.
- `GET /launch` (staff): `{last_day, steps, median_hours, days, cohorts}`. Steps: confirmed on the waitlist, invited, joined,
  finished onboarding, used a suggestion, sent a connect request, had one accepted, posted or answered, came back in week 1
  (24 hours to 7 days after joining) and week 2 (7 to 14 days). `days`: the last 28 UTC days, each person on the day they
  first did the step. `cohorts`: by the week (Monday) the invite was made, last 12 weeks; a "came back" that is not over yet is null.
- `GET /launch/health` (staff): failed set-ups, mail, stuck deliveries, page errors, open reports, appeals, tickets, privacy
  requests and feedback with the oldest time. Live, from the sources the other staff screens use. These count problems, and
  staff see the same exact numbers there, so they are not ranges.
- `GET /today` (staff, `today.py`; web: Today, the first staff screen): `{checked_at, queues, urgent, features, second_person, staff, report_hours,
  safeguards}`: every queue with its count, oldest item and whether it is late, what needs a second person, and which safeguards are off.
- `POST /launch/export` (staff): the figures as CSV; writes `staffaudit.launch_export`; stopped by the `exports` switch.
- Job `staffaudit.launch_figures`: runs hourly, counts once a day, up to the end of the last full UTC day. Table
  `staffaudit_launch_counts` (scope, bucket, metric, low): no member id and no exact number of people.

### Privacy reasoning
- **Nothing new is recorded about a member.** The job reads records Agora already needs: admissions, invites, waitlist
  confirmations, the onboarding state, actions on suggestions, connect requests, times of questions, answers and posts (no text, no
  direct messages), and when in-app notifications were marked read. Each module hands over ids and times only, in memory,
  through its `api.py`; the ids end in `launch.compute`.
- **What Agora does not know is left out, not tracked.** Whether someone only looked at a suggestion is not recorded, so the
  step is "used a suggestion" (saved, skipped or asked to connect). Who sent a first chat or group message is known only to
  the chat engine, so that step is missing, and someone who only chats looks as if they did not come back.
- **Every number of people is a range of five, also the large ones, and it is rounded before it is stored.** Hiding only the
  small cells would not be enough: a total minus a part, or today's total minus yesterday's, would give them away. With
  ranges every such difference is a range too. "Fewer than 5" includes nobody. One corner is left: when several small groups
  are all exactly 4, their total can show that. Staff with the member tools can see more than this about one person anyway;
  the rule is there so that this page and its export never do.
- The median is shown from five people on, in whole hours up to two days and whole days after that.
- **Deleted accounts leave.** Everything is counted afresh from people who are members today, so a deleted account is gone
  from the figures at the next daily count. Exception: rows of confirmed waitlist addresses are deleted when the person joins, so
  a day keeps the highest range it had. Files already downloaded are not changed.
- Staff accounts (admin flag, or admitted by a staff role) and AI agents are not counted.
- "Came back" covers people who joined in the last 90 days: read marks of notifications are deleted after 180 days.

## api.py
- `record(db, principal, action, subject_ids=(), resource=None, reason="")` -> StaffAccess. `resource` is (type, id), "type:id" or None. Non-user ids are dropped.
- `audited(db, principal, action, result, resource=None, reason="", subject_ids=())` -> result: records with subjects taken from member-id keys in the result (user_id, reporter_id, requester_id, seller_id, buyer_id, author_id, owner_id, subject_id, *_user_id ...). One-line auditing for staff routes.
- `break_glass(db, principal, action, subject_ids, resource, reason, grant_id=None)` -> StaffAccess: gate for routes showing member private content (400 without reason, 403 without a matching approved grant when two-person is on).
- `accesses_for(db, user_id)` -> list (for account exports).
- `two_person_on()`.

## Events
None published or consumed.

## Dead side-effect rows (Kimi H1)
- `GET /outbox/dead` (admin): `{total, kinds: [{kind, dead, oldest_at, replayable}]}`. No payloads, keys or errors.
- `POST /outbox/dead/{id}/replay` (admin): dead -> pending, writes a `staffaudit.outbox_replay` access row. Only kinds on `outbox_admin.REPLAYABLE` (idempotent state changes: memberships, blocks, deactivation, mirrors, hides, sign-outs) replay; money kinds answer 409 "quarantined" (reconcile by hand with `agora.ops.money_inventory`), every other kind (DMs, event re-runs, paid resources) 409 too, and so does a row whose `key` was queued again and ran (review L9). Uses only public core APIs.
- `GET /safety-checks` (admin): `{since, scope, total, checks: [{check, count, first_at, last_at}]}`: how often a safety rule failed closed (log lines `safety_check_failed check=<name>`), per process since start. Names and counts only (`safety_metrics.py`).
- Job `staffaudit.dead_letter_watch` (15 min) logs kinds and counts while any dead row exists; alert on that line. Dead rows of the event outbox (`core_event_outbox`) are not covered: needs a core accessor to list by id.

## Health screen

`GET /v1/staffaudit/health` (staff, humans only; web: Operations, Health) returns status lines in plain words, the
slowest route templates, the 24 h error rate, queue depth, and for each module switched on or widened in the last 90
days its first week: members who used it and who did something (any successful write), errors, 95th percentile,
reports about it, members who turned its notices off. People, reports and opt-outs are ranges of five. Request counts
come from `agora.core.metrics`. Job `staffaudit.feature_weeks` (daily) stores a finished week's ranges, deletes the
keyed member hashes and drops request rows older than 35 days.

# Staff access to member data, and what the logs record

Covers OPSEC findings **P1-7** (staff can read member data silently) and **P1-2** (logs record who looked at whom).
Code: `services/agora/modules/staffaudit/`, `services/agora/core/http.py` (log redaction), `infra/caddy/Caddyfile`.

## 1. Staff access audit (P1-7)

**Rule.** Any admin/moderator route that reads or changes a specific member's data records one row in
`staffaudit_access` (staff id, role, action, subject member ids, resource, reason, time), in the same database
transaction as the action. If the audit row fails, the action fails. There is no route to edit or delete rows.

**Routes audited** (one line each, via `staffaudit.api.record` / `audited`):

| Action | Route |
|---|---|
| account.ban / account.unban | `POST /v1/account/admin/users/{user_id}/ban`, `/unban` |
| moderation.queue_view | `GET /v1/moderation/queue` (subjects: reporters and reported members in the page) |
| moderation.assign / resolve | `POST /v1/moderation/queue/{id}/assign`, `/resolve` |
| moderation.audit_view | `GET /v1/moderation/audit` |
| moderation.unban | `POST /v1/moderation/users/{user_id}/unban` |
| moderation.appeals_view / appeal_decide | `GET /v1/moderation/appeals`, `POST /v1/moderation/appeals/{id}/decide` |
| profile.verify_career | `POST /v1/profile/persona/{user_id}/verify-career` |
| escrow.assign_mediator / resolve / apply_split | `POST /v1/escrow/disputes/{id}/mediator`, `/resolve` (when staff), `/apply-split` |
| folklore.moderate | `POST /v1/folklore/admin/statements/{id}` |
| favorloops.review_queue / review | `GET /v1/favorloops/review`, `POST /v1/favorloops/review/{id}` |
| proam.review_queue / review | `GET /v1/proam/review-queue`, `POST /v1/proam/review-queue/{id}` |
| frontdesk.verify / takedown / restore / hide_question | `POST /v1/frontdesk/desks/{id}/...` |
| agents.set_budget | `PUT /v1/agents/budgets/{scope_type}/{scope_id}` (subject when scope is a member) |
| workspaces.operator_tasks_view / operator_task_complete / pool_grant | `/v1/workspaces/admin/operator-tasks...`, `/v1/workspaces/pool/grant` |
| tripwire.hits_view | `GET /v1/tripwire/hits` (subjects: members who touched a decoy) |
| staffaudit.log_view / break_glass_approve / deny | staffaudit's own staff routes |

Not audited (no specific member's data): batch jobs (`/admin/tick`, `run-daily`, `maintenance`, `close-due`, `run-due`,
`provisioning/retry`, fieldverdict model admin), business org status/plan (organisations, not members), publishing
journal setup, tripwire switches/honeytokens. `signedskills` revoke and `ftlabs` lab-staff views use inline role
checks rather than `require_admin`/`require_moderator`; they are listed as follow-ups below.

**What members see** (`GET /v1/staffaudit/me`, humans only): time, the staff **role** (admin/moderator), the action,
the resource type, whether a reason was given, and whether it was break-glass. Decision: members do **not** see which
staff member it was (protects staff from targeted harassment, the standard for trust-and-safety teams) and do **not**
see the free-text reason (it often names the reporter, and showing it to the reported member would enable retaliation).
Staff identity and reason are kept for internal oversight in `GET /v1/staffaudit/log` (admins; reading it is logged).
Entries appear immediately, with one exception: keeping or opening an evidence copy for a serious report (and a second
person's approval to open it) appears once that copy has expired (`moderation/README.md` "Kept evidence").

**Transparency report** (`GET /v1/staffaudit/transparency`, public): total accesses, counts per month and action,
break-glass requests per month and status, and whether the two-person rule is on. No ids, names or reasons.

## 2. Break-glass for member private content

Any staff route that shows member private content (messages, vault entries, manuscripts, workspace files, exports)
must call `staffaudit.api.break_glass(db, p, action, subject_ids, resource, reason, grant_id)` before reading:

- a reason of at least 10 characters is required (400 otherwise); AI agents are refused;
- with `AGORA_STAFF_TWO_PERSON=1`: the staff member first `POST /v1/staffaudit/break-glass`; a **different human**
  staff member approves it (`/approve`) before it expires; the approval is valid for 15 minutes
  (`AGORA_STAFF_BREAK_GLASS_TTL_MINUTES`, 1-60), only for the requester, the same action and resource, and the listed
  members. Every use is recorded with the grant id; approvals and denials are recorded too.
- without the flag, the access is still recorded with the reason and marked break-glass (`break_glass_id="single-person"`).

**Finding from the code review (2026-12-06):** no current route lets staff read member private content. Checked:
every `require_admin`/`require_moderator` route (table above), `payments` admin wallet view (system wallets only),
`vault`, `securemsg`, `publishing`, `workspaces` (no staff read routes). Moderation reports show the reporter's own
text and evidence ids, not the target's private content. So break-glass is ready but not yet wired to a route; any
future route of that kind must use it (code review rule).

## 3. What the logs record (P1-2)

**Before:** (`services/Dockerfile` runs `uvicorn ... --proxy-headers --forwarded-allow-ips *`)
- uvicorn's access log wrote `<real client ip>:<port> - "GET /v1/profile/<member id>?<query> HTTP/1.1" 200`: who
  (IP) looked at whom (member id in the path), plus query strings.
- the app's own line in `core/http.py` wrote the path with member ids (no IP, no query).
- Caddy had no `log` directive, so it wrote no access log (Caddy's default).
- Uncaught tracebacks and other `agora.*` warnings could quote ids/IPs and, with no root handler under uvicorn, went
  through `logging.lastResort` unfiltered.

**After:**
- `RedactingLogFilter` (`core/http.py`), installed by `install_middleware` on the `agora`, `uvicorn`, `uvicorn.access`,
  `uvicorn.error` and `fastapi` loggers, on root and uvicorn handlers, and on `logging.lastResort`:
  uvicorn access records keep their shape with the client address replaced by `-` and the path redacted; every other
  record is formatted then scrubbed of IPv4/IPv6 addresses, id-looking tokens (uuid4 hex, `prefix_<hex>`, dashed
  UUIDs) and query strings; tracebacks are scrubbed too.
- The app access line logs `redact_path(path)`: `/v1/profile/{id}`, `/v1/vault/keys/{id}`, `/v1/assists/user/{id}`.
  The request id is kept for correlation.
- Caddy: one shared `access_log` snippet on every site: drops remote/client IP, port, all headers, TLS details and
  user id; replaces ids and the query string in the URI with `:id`; file `/data/logs/access.log` (caddy-data volume),
  rolled every midnight (UTC) and at 50 MiB, rolled files deleted 12 days later (`roll_at 00:00`, `roll_keep_for 288h`,
  `roll_keep 14`). Checked with `caddy validate` (`scripts/ci_local.sh compose`) and run in `scripts/ci_local.sh edge`.
- engine-edge nginx: no access log for chat, feed or sign-in; the sign-in edge writes one line per refused request with
  the time and the budget's name only, and no error log (nginx error lines carry the client address).
- **Retention: 14 days** for proxy access logs: up to a day of lines in a file, 12 days, up to a day until the next
  deletion. Caddy does this alone while it runs. The host also runs `infra/caddy/log-cleanup.sh` daily
  (`infra/caddy/systemd/agora-log-cleanup.timer`, install steps in docs/RUNBOOK.md) for what Caddy leaves: rolled files
  named by an older Caddy, and a live file while Caddy is stopped or has had no visitor since a restart. The script only
  touches `access*.log` and `access*.log.gz` directly in the `logs` folder of the caddy-data volume (test:
  `infra/caddy/test/log-cleanup-test.sh`). The volume backup leaves that folder out, so backups keep no access logs.

**Recommended (outside this lane's paths):** add `--no-access-log` to the uvicorn command in `services/Dockerfile`
(the app's own redacted line is enough); call `agora.core.http.install_log_redaction()` from `agora/worker.py` and the
neutralground executor after `logging.basicConfig`; apply the same rules to Keycloak, Zulip and
Mastodon logs (they log client IPs by default) and to `docker` json-file log rotation (`max-size`, `max-file`).

## 4. Follow-up: member ids in URL paths

Ids in paths are redacted in our logs, but they still travel in URLs (browser history, any un-redacted proxy, error
trackers). Moving them into request bodies or opaque per-viewer handles is a larger API change, not done here. The 25
routes found (grep of `{user_id}`-style path parameters on 2026-12-06):

1. `GET /v1/profile/{user_id}`
2. `POST /v1/profile/persona/{user_id}/verify-career`
3. `GET /v1/vault/keys/{user_id}`
4. `GET /v1/assists/user/{user_id}`
5. `GET /v1/secondopinion/experts/{user_id}`
6. `GET /v1/proam/profiles/{uid}`
7. `POST /v1/matching/suggestions/{user_id}/save`
8. `POST /v1/matching/suggestions/{user_id}/skip`
9. `DELETE /v1/requests/connections/{user_id}`
10. `POST /v1/requests/connections/{user_id}/follow`
11. `POST /v1/feed/follow/{user_id}`
12. `DELETE /v1/feed/follow/{user_id}`
13. `POST /v1/moderation/blocks/{user_id}`
14. `DELETE /v1/moderation/blocks/{user_id}`
15. `POST /v1/moderation/users/{user_id}/unban`
16. `POST /v1/account/admin/users/{user_id}/ban`
17. `POST /v1/account/admin/users/{user_id}/unban`
18. `DELETE /v1/groups/{group_id}/members/{user_id}`
19. `PUT /v1/groups/{group_id}/members/{user_id}/role`
20. `GET /v1/ledger/groups/{group_id}/credit/{subject_id}`
21. `GET /v1/passport/terms/{kind}/{subject_id}`
22. `PUT /v1/passport/terms/{kind}/{subject_id}`
23. `DELETE /v1/passport/terms/{kind}/{subject_id}`
24. `DELETE /v1/ifwevanish/deposits/{deposit_id}/beneficiaries/{user_id}`
25. `DELETE /v1/frontdesk/desks/{desk_id}/staff/{user_id}`

Other follow-ups: audit `signedskills` admin revoke and `ftlabs` staff engagement views; include
`staffaudit.api.accesses_for` in the account export; optional hold-until-closed delay for investigations.

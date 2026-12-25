# nearmiss: Near-Miss Exchange

Teams share AI-agent failures as tests that other teams can run. Web screen: `/near-miss`.

## What is shared, and only after the member has seen it
Others get the **test** only: the question to ask an agent, the pass rules (must say / must never say / pattern that
must not appear, `pattern_absent`), a short "what a good agent does", severity and tool. The title and the account of what happened stay
in the team. `POST /preview` returns exactly what would be stored and shared; `POST /reports` needs that preview's
`digest`, so nothing is stored that was not shown. Raw text is never stored.

`scrub.py` removes emails (also written out), links, hosts, IPs, keys and passwords, ids, paths, phone and long
numbers, handles, titled names, the team's and its members' names, the names of the groups shared with, and words the
member asks to hide. It is pattern based: it cannot know every name or secret, and writing style can identify a team.
The screen says so and lists capitalised words to check.

Patterns are not regular expressions: `*` any run in a line, `?` one character, `#` one digit, `\` makes the next sign
ordinary, at least 3 ordinary characters. `patterns.py` and `web/src/lib/nearmiss/patterns.ts` match in linear time, so a
pattern from another team cannot hang anybody; the same table tests both.

## Source anonymity
A pool (one group, one circle, or all verified teams) opens only with K teams and K different people (default 3). A
test appears after a delay (24 h), in batches (a lone later one waits up to 7 days), with no time, source or filing
order; each reader gets their own order. Counts of contributing teams stop at K, and
another team counts only after its delay. **A test that is out stays out** when its group leaves, is removed or is deleted
(kept without any name), because what disappears would say whose it was; moderators can take any test down. A filer sees how other teams did only
in whole batches of K answers. Blocks do not filter tests (what disappears would name the author). With K=3 a reader
knows a test came from one of at least two other teams: small circles give limited cover.

## Who
- Sharing: group admins, or every member if an admin turns that on. Humans only.
- Circles: a group's admin makes one and invites groups; each invited group's own admin accepts or declines, or joins
  with the circle's code. An invited group sees who invites it and how many are in, not which. A no, or leaving, means no
  new invitation for 30 days; an invitation that is blocked looks sent. Leaving or being removed deletes what that group
  shared there and is not out yet; removal also changes the code.
- "All verified teams": filing and reading need a member with checked papers or badges (claimed, unverified works do
  not count). `AGORA_NEARMISS_REQUIRE_VERIFIED=0` lets any open group in.
- Give to get: a team must have shared `AGORA_NEARMISS_MIN_CONTRIBUTIONS` (1) before it sees the tests of circles and
  of all teams (`GET /tests` says `locked` and `must_share`); tests sent straight to it are readable at once.
- Withdraw: the filer or a group admin, on purpose; the report and results about it are deleted, and a pool that drops
  under K closes again.

Env: `AGORA_NEARMISS_MIN_TEAMS`, `AGORA_NEARMISS_MIN_CONTRIBUTIONS`, `AGORA_NEARMISS_RELEASE_DELAY_HOURS`,
`AGORA_NEARMISS_REQUIRE_VERIFIED`.

## Routes (`/v1/nearmiss`; 404 for anyone outside the group)
`GET /config` · `GET|PUT /settings` · `GET|POST /circles` · `POST /circles/join` · `POST /circles/{id}/invites|respond|
leave|code` · `DELETE /circles/{id}` · `DELETE /circles/{id}/groups/{gid}` · `POST /preview` · `POST /reports` ·
`GET /reports/mine` · `DELETE /reports/{id}` · `GET /pools` · `GET /tests` · `GET /tests/{id}` ·
`POST /tests/{id}/results` · `POST /tests/{id}/report` · staff: `GET /admin/stats`, `GET /admin/tests/{id}`,
`POST /admin/tests/{id}/remove`.

## api.py, jobs, events
`run_test`, `evaluate`, `FakeRunner`, `release_due`, `export_user_data`, `delete_user_data`, `stats`.
Job `nearmiss.release_due` (hourly, PERIODIC_JOBS). Consumes `user.deleted`, `group.member_left`. Publishes
notifications only (`nearmiss.invite|joined|released`).

Not built: a curated set of public incidents to seed the pools.

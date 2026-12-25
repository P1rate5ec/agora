# travelinganalysis: Traveling Analysis (control plane)

Spec: "Trust between groups" / Traveling Analysis; locked-ideas round 1 #2. Instead of asking for someone's data,
you send your analysis, sealed and timestamped. It runs on the data owner's server with the internet off, and only
a small results table comes back after they approve it. Cheap first version per the locked entry:
**non-regulated data only**, both sides in workspaces, one template ("run my scoring script on your held-out data").

## Flow
1. The owner group's admins keep **datasets** (`datasets.py`): title, description, files, and whether people outside may see
   that it exists (`listed`). Outsiders see title and description only (and a
   private group stays unnamed). Admins still see and can delete the data of an archived group.
2. A person outside the group picks a listed dataset and submits `code_sha256` + manifest `{language, entrypoint,
   allow_free_text, output_schema: {columns: [{name, type: int|float|count|category|bool|text, values?}], max_rows,
   max_bytes}}`. Numeric columns require a `count` column. Only languages this server really runs are accepted.
3. They upload the code (`.tar.gz`, must hash to `code_sha256`). `archive.py` checks it on the server: size bombs, `..` and
   absolute paths, links, devices, sparse files, repeated names, odd names, missing entrypoint. Now the owner hears of it.
4. An owner admin **reads the code** (`GET /packages/{id}/code?path=`, or downloads it; hidden characters are flagged) and
   approves that exact `code_sha256`, or declines. They may set the smallest group shown (`min_count`, default 10,
   never below `AGORA_TA_MIN_COUNT_FLOOR`, 5).
5. An owner admin runs it. The table must match the declared columns, types, labels and sizes, or it is blocked whole and
   can be run again. In a row with a count that is missing or below `min_count` every count, number, yes/no and text is
   hidden, and a row that is the exact total of the others as well. Floats keep 6 significant digits.
6. An owner admin releases the exact table (sealed) or rejects it. At most `AGORA_TA_MAX_RELEASES` (5) released tables per
   requester and dataset in 90 days: many slightly different tables can be subtracted from each other.
While a run works, other changes to that package answer 409 after 5 seconds.
Every step has `AGORA_TA_STEP_DAYS` (30). `/withdraw` ends it for the requester or the owner. However it ends (also: account
deleted or banned, group archived) the stored code and unreleased rows are deleted; `travelinganalysis.sweep_code` retries.

## What the requester learns
Until release nothing about runs: not that one happened, when, how many, whether it was blocked, or how much was hidden.
A requester who joins the owner group stays the requester: no early rows, no say in the decision.

## The container runner (phase 1C, real)
`AGORA_TA_RUNNER=container` (or auto when `AGORA_NEUTRALGROUND_PROVIDER=container`). Stand-in for the data owner's
machine: the same Docker host, a separate locked container per run.
- Archive: stored outside the DB (`AGORA_TA_PACKAGE_DIR`); its sha256 is checked on upload and again before every run.
- Data: `AGORA_TA_DATA_DIR/<owner_group_id>/<data_ref>/` (uploaded as a dataset, or placed by an operator; scoped per group so a package
  cannot name another group's data; regular files only, count/size capped).
- Run: `neutralground.api.sealed_job` with the archive at `/in/a/package.tar.gz` and the data at `/in/b` (both
  read-only), `--network none`, read-only root, non-root, cap-drop ALL, CPU/memory/pids limits, wall-clock timeout
  (`AGORA_TA_TIMEOUT_S`, default 1800). `ground_job.py` unpacks the archive into tmpfs (refusing absolute paths, `..`,
  links and devices), runs the entrypoint with `/in/b` as its argument (isolated Python; it may import the files next to it), takes its **stdout** (a JSON object
  `{"columns": [...], "rows": [[...]]}`, capped) as the result, discards stderr, and writes only `/out/result.json`.
  The ground is destroyed after the run. Evidence recorded on the result: image, limits, exit status, duration,
  verified code hash, data file count and digest (never data).
- The table then goes through the unchanged enforcement and the owner's release step. Verified with real Docker
  (`tests/travelinganalysis/test_container_runner.py`, `AGORA_LIVE_DOCKER=1`, including no network and read-only data).
- Python packages only (python:3.12-alpine, standard library only; no pip at run time). R/Julia need another image.

Outside dev and tests the feature is available only with the container runner, a container provider, and both
`AGORA_TA_PACKAGE_DIR` and `AGORA_TA_DATA_DIR` set (`GET /info`, 503). Uploads go through the app's request size limit
(`max_file_bytes` in `/info`).

## What is still not real (needs a human or later work)
- The "owner's machine" is the Agora host: the Agora operator can read the data and the archive. A real deployment
  puts the runner in the owner's own workspace with an agent that fetches approved jobs and posts tables back
  (`infra/trust-runner/` is the shell reference); not built. Data is copied into the ground (staged), not mounted
  in place, and is capped at 200 MB.
- Small-cell suppression and schema checks reduce, not eliminate, disclosure risk: a malicious script can encode
  information in the allowed numbers. The owner's human review of the code and of the exact table is the real control.
- Regulated human data (health records) must stay on the institution's own machine and needs ethics/legal review
  (see docs/NEEDS_HUMAN.md). Not supported in this version. No confidential computing / attestation.

## Routes (under /v1/travelinganalysis)
- `GET /info`; `GET|POST /datasets`, `PUT|DELETE /datasets/{id}`, `POST|DELETE /datasets/{id}/files?name=` (owner admins)
- `GET|POST /packages`, `GET /packages/{id}`, `GET /packages/{id}/audit`
- `POST /packages/{id}/archive` raw body (requester), `GET /packages/{id}/archive`, `GET /packages/{id}/code?path=`
- `POST /packages/{id}/review` {approve, code_sha256, note, min_count}, `POST /packages/{id}/run` (owner admin)
- `POST /packages/{id}/withdraw`; `POST /results/{id}/decide` {release} (owner admin), `GET /results/{id}`

## api.py
- `submit_package(...)`, `package_status(db, package_id)`, `released_result(db, package_id)`, `validate_manifest(manifest)`
- `export_user_data(db, user_id)`, `delete_user_data(db, user_id)`, jobs `expire_due(db)`, `sweep_code(db)`

## Events
Published: `travelinganalysis.submitted` {package_id, owner_group_id}, `travelinganalysis.released` {package_id, result_id,
seal_id}. Consumed: `user.deleted`, `user.banned`, `group.archived`.

## Stubbed
Job pickup agent on the owner's own workspace (the container runner runs on the Agora host), R/Julia images.

## Web
`web/src/app/(app)/traveling-analysis/` (list, new, `[id]`), components in `web/src/components/traveling/` and `trustchecks/`, client `web/src/lib/api/traveling.ts`.
`?with=group:<id>` fills in a private group that no list shows; it gives no access.

# neutralground: Neutral Ground

A temporary room that two groups open together. Each group brings its own files, both read and approve a program, it
runs in a sealed container, and a result leaves only when an admin of **each** group signed it. Then the room is
wiped. For **non-regulated data only**.

The honest claim: the room protects a group's files **from the other group and from the program they run together**,
by how Agora sets the container up, plus a log. It does not protect them from whoever operates the server (host, root,
Docker daemon): they can read files while the room exists. `attested` is always `false` today.

## How a room lives
`proposed -> open -> (wiping ->) wiped`, `proposed -> cancelled`, `proposed -> failed` (no room could be made; the
invited group can try again or cancel).

1. **Propose** (human admin of group A): to a public or known group, or to a connected person, who picks which of
   their groups takes part when they accept (for private groups). Purpose, 1..30 days, and `run_approval`
   (default on). At most 5 unanswered proposals per group; one without an answer closes after 14 days.
2. **Accept** (human admin of group B). The opener may not be in group B, nor the accepter in group A.
3. **Files**: a member lists `{name, sha256, name_shared}`, then uploads the bytes, which must match. They go to the
   ground (`/in/a` for group A, `/in/b` for group B, read-only for programs), never into the database. The other group sees counts,
   and only the names marked `name_shared`. At most 200 files and 1000 MB per group; the largest single upload is the
   lower of `MAX_INPUT_MB` and the server's request size limit (`limits.max_file_bytes` in the session view).
4. **Programs**: an admin proposes Python source (`program`, both groups can read it) or a `command`, with the names of
   the result files and a time limit. An admin of the other group approves; then it runs, once, as a side effect after
   the approval is stored. An approval covers the program **and** the files: when a file changes, open proposals become `outdated`.
   A room agreed with `run_approval=false` runs an admin's program at once. At most 5 open proposals and 100 programs per room.
5. **Results**: every output file becomes a pending export. It is released on the second signature, sealed, and can be
   downloaded by both groups while the room is open. Either group can decline. Agora holds only the hash of a file that no program made.
6. **Wipe**: by either group's admin, at expiry (admins are warned 24 h before), or when one group closes. It
   stops a running program, voids what is pending and writes a sealed wipe record. Agora keeps the file names and hashes, the
   programs and the log.

### Who decides
A decision (accept, approve, sign) needs a human who is an admin of exactly one of the two groups. Someone in both
groups cannot decide for either, and one person never counts twice. Decisions are checked again when the last one
arrives and before a program starts: one given by somebody who is no longer an admin does not count, and that group's
admins are told. AI agents cannot decide.

### What members see of a result before release
The rough size of all the results of the run together, and the name only if both groups agreed on it before (`output_files`); otherwise "Result N". The exact
size, hash and name come with the release, the running time in steps of ten seconds. A program that saw both sides' files could
otherwise tell something through them. Signers therefore decide on the program they read, not on a preview.
Sessions made by other modules through `api.py` get the real values: never show those to members before release.

## Screen
`web/src/components/collab/neutral-ground` (route `/neutral-ground`, one room at `?room=<id>`; notifications link there).

## Providers
`AGORA_NEUTRALGROUND_PROVIDER`: `fake` (default; in memory) or `container` (`container.py` + `docker_client.py`: Docker
through its CLI, argument lists, never a shell). A room made by one provider is never reported wiped by the other.
Settings (`config.py`, prefix `AGORA_NEUTRALGROUND_`): `PROVIDER`, `DOCKER_BIN`, `IMAGE`, `IMAGE_DIGEST`, `PULL_MISSING`,
`RUN_USER`, `CPUS`, `MEMORY_MB`, `PIDS_LIMIT`, `NOFILE_LIMIT`, `WORK_TMPFS_MB`, `OUT_TMPFS_MB`, `TIMEOUT_S`,
`MAX_TIMEOUT_S`, `MAX_OUTPUT_FILES`, `MAX_INPUT_MB`, `WORK_DIR` (a path the Docker daemon sees).

## What the container provider enforces per run (checked by the live tests)
- Fresh container `agora-ng-<ref>-<run_id>`, labelled `agora.ng.ref=<ref>`; removed (`rm -f`) after every run.
- `--network none` (only `lo`; TCP connect and DNS fail: tested), `--read-only` root (write to `/etc` gives EROFS: tested),
  inputs bind-mounted `readonly` (write fails: tested), private tmpfs `/work` (writable: tested), `/tmp`, `/out`
  (size-capped; `/tmp` and `/out` noexec), `--cap-drop ALL`, `--security-opt no-new-privileges`, `--ipc none`,
  `--user 65534:65534` (tested), `--cpus`, `--memory` = `--memory-swap` (OOM detected via the cgroup `oom_kill`
  counter: tested), `--pids-limit` (tested), `nofile` and `core=0` ulimits, `--pull never` at run time.
- Wall-clock timeout: the job runs via `docker exec` under PID 1 `sleep`; on timeout the container is force-removed,
  which kills the job (tested with `sleep 300` and a 3 s limit).
- Image: `AGORA_NEUTRALGROUND_IMAGE` (default `python:3.12-alpine`), pinned with `AGORA_NEUTRALGROUND_IMAGE_DIGEST=sha256:...`
  (referenced as `repo@digest`; a wrong pin fails provisioning: tested). The image is pulled only at provision time
  (`AGORA_NEUTRALGROUND_PULL_MISSING`, default on).
- Output collection: `/out` is read as a tar stream from inside the container (no host bind for outputs, so no
  symlink tricks on the host); only regular files leave; absolute or `..` paths abort the collection; file count
  (`MAX_OUTPUT_FILES`, 50) and total size (`OUT_TMPFS_MB`, 50) are capped; files are written host-side with `O_EXCL|O_NOFOLLOW`.
- Each run sees a snapshot of the staged files (hard links in its own folder), so a file cannot change between the
  hash check and the program. Containers log nothing (`--log-driver none`); what a program prints is discarded.
- At most 4 runs at a time per host. Refused outputs are removed at once.
- Destroy: the room's folder is renamed first (nothing new can enter), every container with the room's label is
  removed, then the folder is deleted. If Docker does not confirm, the room stays `wiping` and the job tries again.
  Every room also carries its expiry on the host, so a sweep removes it even if the database lost it.
  Files are unlinked, **not** securely overwritten.

## What still needs a confidential-computing provider ("even Agora can't look"): a human/vendor decision
- Hardware: confidential VMs (AMD SEV-SNP or Intel TDX) so the host cannot read memory; Vultr support unverified;
  IONOS (Frankfurt) and the major clouds offer it. Pick a vendor and account (see `docs/NEEDS_HUMAN.md`).
- Remote attestation verified **before** any upload (measured image + launch digest), with `attested=true` recorded
  in the session and the wipe seal; today `attested` is always `false`.
- Uploads encrypted end to end to a key released only to the attested VM (per-group upload endpoints), so inputs
  never pass through Agora in clear; per-session disk key destroyed at wipe.
- An egress gateway on the ground that refuses any artifact whose hash is not released.
- Physical-access attacks on these chips were shown in 2025, so even then the claim is "partner and remote attackers".

## Routes (under /v1, signed in; outsiders get 404)
- `POST /neutralground/sessions` {group_a_id, group_b_id | invite_user_id, purpose, meta, ttl_days, run_approval}
- `GET /neutralground/sessions?limit&offset`; `GET /neutralground/sessions/{id}`
- `POST /neutralground/sessions/{id}/accept` {group_id?}; `POST .../cancel` (withdraw or decline); `POST .../wipe`
- `POST /neutralground/sessions/{id}/manifest` {group_id, items}; `DELETE .../manifest/{item_id}`
- `POST /neutralground/sessions/{id}/inputs?group_id=&name=` raw body = the file
- `POST /neutralground/sessions/{id}/runs` {program, args | command, summary, timeout_s, output_files}; `GET .../runs`
- `POST /neutralground/runs/{id}/approve`, `POST /neutralground/runs/{id}/decline` (or withdraw)
- `POST /neutralground/sessions/{id}/exports` {artifact_name, sha256, summary}
- `GET /neutralground/exports/{id}`, `POST .../sign`, `POST .../decline`, `GET .../content`
- `GET /neutralground/sessions/{id}/audit?limit&offset&newest_first` (the other group's people appear as their group)

`approve` answers when the program has ended; poll `GET .../runs` meanwhile.

## api.py (raises agora.core.errors: 404 outsider, 403 role, 409 state, 400 input)
- `open_session(db, group_a_id, group_b_id, opened_by, purpose, meta) -> dict`: a `managed` room for a module whose own
  two-sided agreement fixes what runs. `accept_session`, `session_status`, `submit_manifest`, `stage_input`,
  `request_export`, `sign_export`, `export_is_released`, `wipe`, `expire_due`, `list_runs`, `released_output`.
  In a managed room members can only read, cancel and wipe through this module's own routes (409 otherwise), and the
  opening module announces the steps itself.
- `run_job(db, session_id, user_id, command, summary="", timeout_s=None) -> dict`: runs at once, in the caller's
  transaction. Only in managed rooms or rooms agreed without approvals; otherwise 403.
- `sealed_job(inputs, command, *, purpose, timeout_s=None) -> dict` (`oneshot.py`): provision, stage, run once, read
  `/out`, destroy, in one call. No session, no rows, no signatures: only for modules that gate the output themselves
  (Forgetful Referee, Traveling Analysis, Look Then Pay).
- `export_user_data(db, user_id) -> dict`, `delete_user_data(db, user_id)`.

## Leaving, deletion, export
A person who leaves a group, loses the admin role, is banned or deletes their account loses their standing decisions.
Deleting an account removes the person from the module's rows; the group's files stay until the room is wiped. The data
export holds the person's own rooms, listed files, programs, requests and log lines, never file contents or the other group's data.
When a group is archived its proposals close and its rooms are wiped.

## Events
Published: `neutralground.proposed` {session_id, group_a_id, group_b_id}, `neutralground.opened` {session_id, expires_at},
`neutralground.export_released` {session_id, export_id, sha256, seal_id}, `neutralground.wiped` {session_id, seal_id, reason}.
Consumed: `group.member_left`, `group.role_changed`, `group.archived`, `user.banned`, `user.deleted`.
Without the seal module (switched off) nothing fails: the timestamps are missing.

## Execution isolation (security lane 7; details in docs/security/EXECUTION_ISOLATION.md)
- `AGORA_NEUTRALGROUND_EXECUTOR=remote`: the API never drives Docker. `remote.py` sends every ground operation as an
  Ed25519-signed envelope (`jobspec.py`) to the execution worker (`python -m agora.modules.neutralground.executor_worker`,
  AGORA_ROLE=executor, holds only the public key). A `run` envelope carries the job spec: approved input hashes,
  code hash, pinned image, output schema + hash, limits, budget (one run), expiry; the worker checks signature,
  expiry window, single use and every hash before running. Keys: `python -m agora.modules.neutralground.jobspec keygen`.
- Production refuses: an image not pinned by digest (`name@sha256:...`), and the container provider with the local
  executor in any process whose AGORA_ROLE is not `executor` (`Settings.problems` and `build_provider`).
- Every run is bound to approved inputs: session runs may see only files whose hashes are in the sealed manifests;
  one-shot jobs exactly their inputs. `output_files` / `max_total_bytes` drop anything else (`output_rejected`).
- One-shot jobs get their own `ngjob*` directory, destroyed in `finally`; `sweep_stale_grounds` (periodic job) and the
  worker at startup delete leftovers of a crashed process. Session grounds keep staged inputs until wipe/expiry.
- Kill switches (tripwire): "execution" refuses `stage_input`, `run_job`, `sealed_job` (503); "exports" refuses
  `sign_export` and `released_output` (503).

## Not built
Confidential-computing provider and attestation (above), a remote room host separate from the execution worker, a job queue (a program runs inside
the approving request, bounded by its time limit), secure erase.

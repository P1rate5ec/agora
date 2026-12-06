# Execution isolation (Neutral Ground)

Status: partly implemented (security lane 7). This page says which parts are code and tests today and which need
real servers.

## Verified current state (before this lane)
Verified against the code (`services/agora/modules/neutralground/`):
- Per run, a fresh container: `--network none`, `--read-only`, `--cap-drop ALL`, `no-new-privileges`, non-root
  `65534:65534`, `--ipc none`, CPU/memory(+swap)/pids/nofile limits, `core=0`, tmpfs `/work` `/tmp` `/out`, inputs
  bind-mounted read-only, `--pull never` at run time (`docker_client.py` `ContainerSpec.args`). Confirmed.
- Outputs read as a tar stream, regular files only, safe relative names, file-count and size caps, `O_EXCL|O_NOFOLLOW`
  writes (`container.py` `_collect`). Confirmed. stdout/stderr discarded.
- **But** this is workload isolation, not host isolation: the API process itself stages plaintext inputs on the
  Agora host (`stage` writes to `AGORA_NEUTRALGROUND_WORK_DIR`, default `/tmp/agora-ng`) and runs the `docker` CLI,
  i.e. the internet-facing control plane has root-equivalent control of the host's Docker daemon. A bug in the API
  is a host compromise and exposes every staged input. Default seccomp/AppArmor, shared kernel; no gVisor/Kata.
- The image was pinned only if `IMAGE_DIGEST` was set; nothing required it in production.
- One-shot jobs used a per-job directory destroyed in `finally` (confirmed), but a crash left it forever.
  Session grounds keep staged inputs until wipe/expiry (by design: several runs per session).

## Implemented now (code + tests with fakes; no Docker, no network)
1. **Digest pin required in production**: `Settings.problems` and `build_provider` refuse an image that is not
   `name@sha256:<64 hex>` (or `IMAGE_DIGEST`). The worker also refuses job specs naming another image.
2. **Control plane may not drive Docker in production**: env=production + container provider + local executor is
   refused unless `AGORA_ROLE=executor` (API and periodic worker must use `AGORA_NEUTRALGROUND_EXECUTOR=remote`).
3. **Remote executor with signed jobs** (`jobspec.py`, `remote.py`, `executor_worker.py`): the API holds an Ed25519
   private key, the worker only the public key. Every operation is a signed envelope with `job_id`, `iat`, `exp`.
   The run spec carries approved input hashes, code hash (command), pinned image, output schema and its hash,
   limits and budget (exactly one run, max wall time, max output bytes). The worker refuses bad signatures, expired
   or over-long windows, replays (job_id cache), any hash mismatch, a different image, over-budget limits, and
   staged files outside the approved hashes. Worker startup refuses: no verify key, holding the signing key,
   role != executor, unpinned image (production). Entry point: `python -m agora.modules.neutralground.executor_worker`.
4. **Inputs bound to approval**: session runs see only files whose hashes are in the sealed manifests; one-shot jobs
   exactly their inputs. Output schemas drop unexpected files (`output_rejected`; the Referee allows only `answer.json`).
5. **Per-job plaintext cleanup**: one-shot grounds get `ngjob*` directories (fresh per job, destroyed in `finally`,
   tested also when the start fails); `neutralground.sweep_stale_grounds` (30 min) and the worker at startup remove
   leftovers older than `ONESHOT_MAX_AGE_S`.
6. **Kill switches**: tripwire "execution" refuses staging, runs, one-shot jobs and Referee runs (503 before any
   erase); "exports" refuses export signing and reading released outputs.

## Still true with the remote executor (honest limits)
- Inputs pass through the API process memory on the way to the worker (not to its disk). End-to-end encryption to
  the worker (or to an attested VM) is not built.
- Envelope signatures give integrity, expiry and single use, **not confidentiality**: the API-worker link must be
  TLS/mTLS on a private network (not built; the worker's server is plain HTTP for a local reverse proxy).
  Worker responses are not signed.
- The replay cache is in memory: a worker restart within an envelope's lifetime (default 5 min, max 15) could accept
  a replay. Use one worker process or a shared cache.
- The worker host operator can read staged inputs and container memory. Container escape = worker host compromise
  (but no longer API/DB compromise).
- Session runs are still synchronous in the HTTP request.

## Target design (needs real servers, accounts and decisions)
1. **Separate execution host(s)**, no inbound internet, reachable only from the API over mTLS; no DB credentials,
   no app secrets; its own disk encryption; staged inputs on tmpfs or an encrypted per-job volume destroyed after.
2. **Stronger sandbox**: gVisor (`--runtime=runsc`) as a first step, then per-job microVMs (Firecracker / Kata) so a
   kernel exploit inside a job does not own the worker.
3. **Broker**: a queue between API and workers (signed specs as today), so runs are async, retried and budgeted
   per group; workers pull jobs rather than accept inbound connections.
4. **Dual-control exports at the edge**: an egress gateway on the execution side that releases an artifact only
   when both groups' signatures for that exact hash are presented (today the API enforces 2-of-2 and serves bytes).
5. **Confidential computing** (AMD SEV-SNP / Intel TDX) with remote attestation verified before upload and inputs
   encrypted to the attested VM, for "even Agora cannot look" (see the module README; vendor decision pending).
6. Image supply chain: build the job image in CI, sign it (cosign), pin its digest in config, verify the signature
   on the worker.

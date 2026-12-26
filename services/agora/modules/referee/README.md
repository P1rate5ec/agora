# referee: the Forgetful Referee (control plane)

Spec: "Trust between groups" / Forgetful Referee; locked-ideas round 1 #5. A neutral AI reads both sides'
secrets in a sealed environment, answers a few agreed yes/no questions, then is erased. Ends the "you show me
yours first" standoff. **A verdict is a strong hint, not proof**: a side can plant hidden instructions in its
material to steer the referee (it is told to answer `cannot_say` when it notices, which is not a guarantee).

## Flow
1. A person proposes to another person or a group (`{"kind": "user"|"group", "id"}`) with 1 to 5 questions, for
   themselves or a group they administer. For a group its human admins act; other members only look. People who cannot
   be contacted are "not found"; a group none of whose admins can be contacted "cannot take part right now" (one answer
   for every cause). One open check per pair (409).
2. Questions are screened (`screening.py`): NFKC first, Latin letters and ordinary punctuation only (no invisible or
   look-alike characters), one question ending in `?`, starting like a yes/no question, at most 200 characters,
   `moderation.api.check_text`, and a heuristic extraction screen (open question words, "list/quote/repeat", character,
   prefix and suffix probing, comparisons with any number in digits or words, quoted strings, credentials, either/or,
   instruction tampering, markup, the same question twice). `POST /referee/screen` dry-runs it and adds `notes` for
   questions this server's referee will always answer "cannot say" to.
3. Both sides approve the exact list (`version`); **any edit bumps the version and resets approvals** (the editor's
   approval counts for the new version). Edits stop once a secret is in.
4. Each side submits its text once (people only). Blank text and text longer than the configured reader takes are
   refused, never cut. It is stored only as AES-256-GCM ciphertext under its own random data key, which is stored only
   **wrapped** by a per-session key in the KeyService, outside this database (`keys.py`). Its SHA-256 is sealed for the
   submitter (if the seal module runs).
5. When both are in, the session runs **once** through the `SealedRunner`. The output must be exactly one JSON object
   `{question_id: "yes"|"no"|"cannot_say"}` with the approved ids; anything else, or a runner failure, records
   `cannot_say` for every question and `output_valid: false`. A refusal *before* reading (paused, over budget) uses
   nothing up: the request fails and can be repeated.
6. Both sides are told, the per-session key is **destroyed in the KeyService**, ciphertexts and wrapped keys are deleted,
   and an **erasure record** is sealed (`referee.erasure/v3`: counts, no hash of either text). If the key service is down
   the columns are cleared and `destroy_pending_keys` retries. Limits: `docs/security/KEYS_AND_ERASURE.md`.
7. Cool-down: after a run the same two parties, the person who asked, and any group that person runs must wait
   `AGORA_REFEREE_COOLDOWN_DAYS` (14; HTTP 429). Checked when proposing and again when agreeing.

## Every way it ends erases the texts
Answered; failed run; cancelled by either side; **expired** (`AGORA_REFEREE_PROPOSAL_DAYS` 14 for an unanswered proposal,
`AGORA_REFEREE_SECRET_DAYS` 7 once agreed; job `referee.expire_due`, and at once when somebody opens an overdue check);
a party deleted, banned, or blocked by the other; a group archived; a lost key. All closings look the same to the other
side. A crash rolls the request back: a waiting text stays encrypted until one of the above.

## What each side sees (`view.py`)
Names, questions, approvals, whose turn it is, *whether* the other side submitted. Never: the other side's text, its
hash, which of its people acted, or when it submitted. A private group's name appears to the other side once that group
has approved something. The SHA-256 of a side's own text stays visible to the people who act for that side.
Row locks on every change plus unique `(session_id, side)` and `(origin, origin_ref)` keep simultaneous actions right.

## Runners: where the secrets are read (phase 1C)
Chosen by `AGORA_REFEREE_RUNNER` = `ground` | `local` | `hosted` | `auto` (default; `runner.select_runner_name`):
- **`ground`** (`sealed.GroundRefereeRunner`; auto when `AGORA_NEUTRALGROUND_PROVIDER=container`): the local
  deterministic matcher (`matcher_job.py`, standard library only) runs as a **one-shot sealed job on Neutral Ground**
  (`neutralground.api.sealed_job`): party A's secret at `/in/a/secret.txt`, B's at `/in/b/secret.txt` (read-only),
  the approved questions as arguments, `--network none`, read-only root, non-root, CPU/memory/pids/time limits. It
  writes only `/out/answer.json`; any other output file, a failed run or invalid JSON gives `cannot_say` for every
  question and `output_valid: false`. The ground (staged secrets included) is destroyed right after the run.
  Verified with real Docker (`AGORA_LIVE_DOCKER=1`, `tests/referee/test_referee_sealed.py`).
- **`local`** (`sealed.LocalMatcherRunner`; auto when an Anthropic key is set **without** zero-retention
  confirmation): the same matcher in the API process, vectors from `agora.core.embeddings` (self-hosted model if
  configured). No network.
- **`hosted`** (`InProcessLLMRunner`): sends both secrets to the configured LLM in the API process. Auto only when
  `AGORA_ANTHROPIC_API_KEY` is set **and** `AGORA_REFEREE_ZERO_RETENTION=1` (a human confirmed zero-data-retention
  terms; the AI gateway also needs its own confirmation, `AGORA_LLM_ZERO_RETENTION=1`, docs/RUNBOOK.md "Before AI is switched on"); with no key it is the in-memory FakeLLM (dev/tests; nothing leaves). It cannot run in the sealed container
  (no network there). Secrets go in the user message between markers, never in the system prompt.

**The matcher** answers only overlap/similarity questions ("Do the two projects overlap?", "Are the datasets
identical?"): cosine of feature-hashing vectors (same algorithm as `HashingEmbedder`, tested for equality),
`>= 0.30` yes / `< 0.10` no (strict words identical/same/duplicate: `>= 0.95` / `< 0.70`), in between or fewer
than 5 content words on either side -> `cannot_say`; every other question -> `cannot_say`. Thresholds:
`AGORA_REFEREE_MATCH_YES|NO|STRICT_YES|STRICT_NO|MIN_TOKENS`. Planted instructions cannot steer it, but a side can
pad its material with the other's likely vocabulary: still a strong hint, not proof.

Outside dev and tests `runner.availability()` refuses to start when nothing real is configured (`GET /referee/info` says
so; proposals and submissions answer 503); the FakeLLM never stands in for a referee there.

## What is still not sealed/attested (needs a human or hardware)
- No runner is confidential computing (`attested` is always `false`). With the container ground the Agora host
  operator can read the staged secrets and container memory; the staged files sit briefly under
  `AGORA_NEUTRALGROUND_WORK_DIR` (put it on tmpfs) and are unlinked, not securely overwritten.
- Secrets are decrypted by the API process before staging; while a check is open, whoever controls both the database and
  the key service (the Agora operator) can read them.
- "Erased" means Agora deleted its copies; it cannot prove what a hosted LLM provider kept. The hosted path needs
  an Anthropic key and signed zero-retention terms (human; `docs/NEEDS_HUMAN.md`).
- The real thing: a confidential VM/enclave (AMD SEV-SNP / Intel TDX) with remote attestation, secrets encrypted by
  each party to the attested key, a local open-weight model inside, no disk and no other network.

## Routes (under /v1)
- `GET /referee/info`; `POST /referee/screen` {questions}
- `POST /referee/sessions` {party_a, party_b, questions, purpose} (human)
- `GET /referee/sessions`, `GET /referee/sessions/{id}` (members of either party)
- `PUT /referee/sessions/{id}/questions` {questions} (actor of either side, human)
- `POST /referee/sessions/{id}/approve` {version} (human)
- `POST /referee/sessions/{id}/secret` {content} (human; runs automatically when both are in)
- `POST /referee/sessions/{id}/cancel` (erases any submitted secret)
- `GET /referee/sessions/{id}/audit`

## api.py
- `run_check(db, party_a: dict, party_b: dict, questions: list[str], secret_a: str, secret_b: str, requested_by: str,
  origin: str, origin_ref: str | None = None) -> dict` for modules that already hold both parties' agreement to the
  exact questions (escrow Deal Card, Look Then Pay). Screens, encrypts, seals hashes, runs once, erases. One check per
  `(origin, origin_ref)` (409 on repeat). Returns `{session_id, answers, questions, output_valid, attested,
  erasure_seal_id, secret_seals: {a, b}}`. Not subject to the pair cool-down (the origin ref is the limit).
- `propose_session(db, proposer_id, party_a, party_b, questions, purpose="") -> dict`
- `get_result(db, session_id) -> dict` (answers only when `status == "done"`)
- `screen(questions) -> {"ok", "questions", "problems"}`
- `destroy_pending_keys(db) -> int`, `expire_due(db) -> int` (periodic jobs), `export_user_data`, `delete_user_data`

## Events
Published: `referee.proposed` {session_id}, `referee.answered` {session_id, origin, origin_ref}. Consumed: `user.deleted`,
`user.banned`, `group.archived`, `moderation.blocked`. Notifies: `referee.proposed|edited|agreed|waiting|answered|cancelled|expired`.

## Stubbed
Attestation, per-party encryption to an enclave key, an open-weight LLM inside the sealed ground. No feature flag.

## Web
`web/src/app/(app)/forgetful-referee/` (list, new, `[id]`), components in `web/src/components/referee/` and `trustchecks/`, client `web/src/lib/api/referee.ts`.
`?with=group:<id>` fills in a private group that no list shows; it gives no access.

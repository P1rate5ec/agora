# ftlabs: Agora fine-tuning labs

Field-specific labs (for example "Structural biology lab") where Agora's own expert team helps a group fine-tune a model
for its field. The module covers the whole engagement: request, plan, agreement, data and permission, training runs,
results, acceptance, hand-over. The default training backend is a **practice** one that trains nothing and is labelled as
practice everywhere; a real backend (`training_torch.py`) trains on a computer of Agora's own.

## The journey
`requested -> scoped (plan proposed) -> agreed -> training -> trained -> accepted -> handed_over`, or
`declined` (lab, before agreement), `failed` (lab, after agreement), `cancelled` (group).

- **Request**: a group member says what the model should get better at. At most 5 open requests per group.
  Blocks count here too: if everybody in the lab's team blocked the member, or the member blocked all of them, the lab cannot
  take a request from that member (403); team members on either side of a block are not told about the request.
- **Plan** (lab staff): starting model, where training runs, note, milestones, proposed settings (compute estimate), how the
  result is accepted, price. Every change is a new version. A lab has a number of places; a plan needs a free one.
- **Agree** (human group admin, 18+): the request names the SHA-256 of the plan (`terms.sha256`), so an older version
  cannot be agreed to. With a price, a draft `escrow` deal is made (buyer = group, seller = who proposed the plan); if that
  fails, nothing is agreed. Whoever proposed a paid plan cannot agree to it.
- **Data sources**: a description (whitelisted keys), licence, who gave permission, and the file's SHA-256. The file goes to
  the training computer (`POST .../sources/{id}/file`, UTF-8 text, one example per line; or placed there by staff) and
  never into the database. Permission is for this engagement and this training place.
  - *Withdraw*: by the person who registered it (also after leaving the group, see `GET /my-sources`) or a group admin.
    Stops training that uses it, deletes the file, removes every model made from it that is not handed over yet.
  - *Confirm again* is asked when that person leaves the group or Agora, or the plan moves training elsewhere.
- **Training runs** (lab staff start; staff or a group admin stop): a `queued` row, run by the worker (below). The starting
  model is always the agreed one.
- **Results**: see "Acceptance". **Request changes** sends the group's remarks to the lab.
- **Hand-over** (group admin, 18+): the stored weights are hashed again and must equal the accepted SHA-256. Ownership goes
  to `ipregistry` (as the group's rulebook says, or the group itself without one; each used data source becomes a `derived_from` edge). `registration` says `registered`,
  `unavailable` (ipregistry off) or `failed`; `POST .../handover/register` tries again. The data files are deleted at
  hand-over; the model stays until a group admin removes it (`remove-files`).

Both sides are notified at each step (`ftlabs.*` kinds, `data.link` opens the page), and `history` records what happened,
when and by whom. Lab staff who open or change a group's engagement are written to the staff audit log.

## Acceptance
A group admin always decides, about one exact model: a finished run and the SHA-256 of its weights.
- `exam`: the plan names one of the group's own House Exams, pinned to its version and questions. An exam needs one
  earlier run (a baseline) before a plan can name it; so an empty exam cannot be used. A run can be linked only when it is
  on that version, answers every question, did not leak, ran after the model was finished, does not use a built-in model,
  carries the model's tag (`model_tag`, from the run and its weights) as model name, and is the latest such run.
  The tag is typed by whoever runs the exam: House Exam does not itself prove which weights answered. So the link is a
  **statement by two people**: one side (a group member or lab staff) adds the run (`evals`), someone from the other side
  confirms or refuses it (`evals/{id}/confirm|refuse`, a refusal needs a reason). Lab staff always speak for the lab,
  also when they are in the group. Only a confirmed result counts; the page, the record and the history name both.
- `manual`: no exam. The admin writes how the group checked the model, and the record says no exam was used.

Neither an exam result nor the acceptance reports anything to the payment deal: its milestone is always "both sides sign
off", on the deal's own page (escrow's own delivery and review rules apply there).
At acceptance and at hand-over every file of the model is hashed again and must equal what the run recorded.

## Without the neighbours
- `houseexam` off: plans use `manual`. A plan that names an exam needs a new version.
- `escrow` off: a plan with a price is refused. `ipregistry` off: hand-over works and says that ownership is not registered.
- `GET /options` tells clients what can be offered.

## Training runs in the worker
Worker job `ftlabs.run_training` (every minute, `jobs.run_due`): claims a row with a 5-minute lease, follows running
jobs, starts waiting ones while the training computer has room (`AGORA_FTLABS_MAX_RUNNING`, default 1), and finishes
them. A waiting run whose data needs a new confirmation does not start. The end of a run is recorded
under the engagement's lock and only by the worker that holds the lease, so a stop or a withdrawn permission that came
first wins, and the files of a run that did not succeed are deleted. A worker that restarts follows the runner it had
already started. A finished run needs whole safetensors files. A run whose computer stops answering is tried 3 times; other problems wait for a person. `max_hours` in the spec is the time
limit (default 24). Failures have a code; members see its plain text (`failures.py`), the detail is in the runner's log.

## Backends
`AGORA_FTLABS_BACKEND=fake` (default) | `torch`. Production refuses `fake` unless `ftlabs` is in `AGORA_ALLOW_FAKE_PROVIDERS`.
- **fake**: finishes after about 90 seconds with made-up numbers and a valid, empty safetensors file, labelled `practice`.
- **torch**: `pip install -e '.[training]'`, `AGORA_FTLABS_ARTIFACT_DIR`, `AGORA_FTLABS_DATASET_DIR` (both shared by API and
  worker). `start` launches `training_runner.py` in its own process with a short environment (no Agora secrets, model hubs
  offline) and returns; progress and cancel go through files in `runs/<job>-<attempt>/`.
  - Data: `<dataset dir>/<engagement id>/<source id>/data.txt`. A run gets the files of its own registered sources and nothing
    else, checks each SHA-256 on the bytes it uses, and keeps every 10th example aside to measure the result.
  - Only `agora_managed` engagements run here; it never reads a group's own workspace.
  - Models: `<artifact dir>/models/<engagement id>/<job id>/`, safetensors only. The worker measures files itself.
  - Methods: `lora`, `full`. `qlora` is refused (needs bitsandbytes and a graphics card).
  - Starting models (`basemodels.py`): `tiny-gpt2` (random, a test of the equipment) and the local folders listed in the
    JSON file `AGORA_FTLABS_BASE_MODELS` (`key`, `label`, `path`, `licence`, `licence_url`, `params_b`). No downloads, no pickle
    weights, no code from model folders. The licence is shown before the group agrees.

**Proven** on CPU with torch, transformers and peft installed: LoRA and full fine-tunes of `tiny-gpt2` and of a small Llama model
loaded from a local folder, the runner process, cancel, and the journey from upload to hand-over. Run:
`AGORA_LIVE_TRAINING=1 OMP_NUM_THREADS=2 pytest tests/ftlabs/test_training_live.py` (skipped otherwise).
**Not proven**: a real published base model, GPU runs, several GPUs, quality of results.

## Job spec (`training.py`)
`{method, params_b, train_tokens_m, epochs, learning_rate, batch_size, max_seq_len, gpu: a100-80g|h100-80g|l40s, gpus,
lora_rank?, lora_alpha?, max_steps, seed, max_hours}`. Compute estimate: FLOPs ~ 6*N*T (full) or 4*N*T (LoRA/QLoRA) at 35%
utilisation of the GPU's dense bf16 peak: order of magnitude only.

## People
- Lab staff need the platform role `ftlab_staff` (or admin) AND a row in the lab's team. Admins create labs and manage teams.
- AI agents may read and write cards as members of a group; every other action needs a human.

## Routes (`/v1/ftlabs`)
`GET /options`, `POST /estimate`, `GET|POST /labs`, `PATCH /labs/{id}`, `POST /labs/{id}/staff`, `DELETE /labs/{id}/staff/{user}`,
`POST /labs/{id}/engagements`, `GET /engagements`, `GET /engagements/{id}`, `GET .../progress`,
`POST .../scope|agree|end|cards|sources|jobs|evals|evals/{id}/confirm|evals/{id}/refuse|accept|request-changes|handover|handover/register|remove-files`,
`POST .../milestones/{n}/done|open`, `POST .../sources/{id}/confirm|file`, `GET /my-sources`, `POST /sources/{id}/withdraw`,
`POST .../jobs/{id}/cancel|retry`, `GET .../jobs/{id}/exam-runs`, `GET .../jobs/{id}/files/{name}`, `GET .../exams`.
Non-participants get 404.

## Files
`common.py` (roles, locks, plan hash, history, notifications), `service.py` (labs, plan, agree, end), `sources.py`, `jobs.py`,
`exams.py` (which runs count), `acceptance.py`, `cards.py`, `views.py`, `datasets.py`, `storage.py`, `basemodels.py`.

## api.py
`engagement_summary(db, engagement_id) -> dict | None`, `validate_spec(spec) -> dict`, `estimate(spec) -> dict`,
`export_user_data(db, user_id)`, `delete_user_data(db, user_id)`.

## Events
Publishes `ftlabs.requested`, `ftlabs.agreed`, `ftlabs.evaluated` {engagement_id, run_id, passed}, `ftlabs.ended`,
`ftlabs.handed_over`. Consumes `user.deleted`, `group.member_left`.

## Not built
Training on the group's own workspace or on rented GPUs, staff scheduling, the service agreement for expert work.

# Fine-tuning labs

Module `ftlabs`. Web screens: `/fine-tuning-labs`. How to switch features on and watch them: [README](README.md).

## What members get

A group asks Agora's expert team to fine-tune a model for its field, agrees a plan, provides data with permission, and accepts one exact model before it is handed over. The default backend is practice only: it trains nothing and says so.

## Who can use it

Group members request; a group admin (adult) agrees and accepts; lab staff need the `ftlab_staff` role and a place on the lab's team.

## Settings and keys

- Channel: `AGORA_FEATURE_FTLABS` or `ftlabs` in `release_manifest.json`
- `AGORA_FTLABS_BACKEND` (`fake` or `torch`), `AGORA_FTLABS_ARTIFACT_DIR`, `AGORA_FTLABS_DATASET_DIR`, `AGORA_FTLABS_BASE_MODELS`, `AGORA_FTLABS_MAX_RUNNING`

## What must be on first

- A staffed expert team, a training computer with shared storage, and a service agreement for expert work
- An admin creates the lab and its team. Exam-based acceptance needs `houseexam`; priced plans need `escrow`; ownership registration needs `ipregistry`.

## What starts running

- Worker jobs: `ftlabs.run_training` (every minute)
- A job every minute starts and follows training runs.

## What to watch

- Staff tab "Labs" on /feature-queues
- Log lines `training run %s: this pass failed`, `training failed`, `could not register ownership of a handed-over model`
- Worker log `job ftlabs.run_training failed`

## Member questions

**Is this a real model?**
Only if the run is not labelled "practice". The practice backend produces empty files and made-up numbers.

**Can we withdraw our data?**
Yes. The person who registered it or a group admin can; training stops and models made from it that were not handed over are removed.

**Who owns the model?**
On hand-over it is registered as your group's rulebook says, or to the group.

**Where is our data?**
On the training computer, never in the database; it is deleted at hand-over.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `ftlabs.run_training`.
- Running trainings are no longer followed; stop them first.

## Export and deletion

- Export holds engagements the member took part in; account deletion is handled by `delete_user_data`. A data source asks to be confirmed again when its registrant leaves.
- The member's data download includes this feature's records even while it is off.

## Limits

- 5 open requests per group, 10 MB per data file, 7 days per run at most. No GPU run or published base model has been proven.

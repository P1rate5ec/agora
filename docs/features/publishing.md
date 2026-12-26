# Publishing

Module `publishing`. Web screens: `/publishing`, `/paper/{id}`. How to switch features on and watch them: [README](README.md).

## What members get

Groups draft a manuscript, confirm authorship for each exact version, post it as a preprint and run peer review with optional anonymous reviewers. Overlay journals are a further switch.

## Who can use it

Group members who are people; posted papers are readable by anyone once the module is `ga`.

## Settings and keys

- Channel: `AGORA_FEATURE_PUBLISHING` or `publishing` in `release_manifest.json`
- `AGORA_PUBLISHING_REAL` = `1` for real deposits, with `AGORA_ZENODO_URL` and `AGORA_ZENODO_TOKEN`, and `AGORA_CROSSREF_URL`, `AGORA_CROSSREF_PREFIX`, `AGORA_CROSSREF_LOGIN`, `AGORA_CROSSREF_PASSWORD`, `AGORA_CROSSREF_EMAIL`
- `AGORA_FLAG_JOURNALS` = `1` for overlay journals (needs a real board and an ISSN)

## What must be on first

- Zenodo, ORCID and Crossref accounts for real DOIs. Without them the screens say there is none.

## What starts running

- Worker jobs: `publishing.send_reminders` (every day)
- Deposits run as side effects after a request and resume after failure; a daily job reminds reviewers.

## What to watch

- Staff tab "Journals" on /feature-queues; `GET /v1/publishing/admin/conflicts`
- Log lines `deposit failed (%s), attempt`, `DOI registration refused`
- Side-effect dead letters of the publishing kinds; worker log `job publishing.send_reminders failed`

## Member questions

**Why did my paper go back to draft?**
A new version, author change or edited details needs every author to confirm again.

**Can I delete a posted paper?**
No. You can mark it withdrawn with a public reason.

**Are reviewers really anonymous?**
Their name is shown to nobody, but whoever invited them knows whom they asked, and style can give someone away.

**Why is there no DOI?**
A DOI is only requested when the page is public and the registry is set up.

**Is posting a preprint a patent?**
No, and publishing can end patent rights.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `publishing.send_reminders`.
- Posted papers' public pages answer 404 while off, which breaks any DOI already registered. Do not switch off after real DOIs.

## Export and deletion

- Export holds manuscripts and reviews. Account deletion removes unposted authorship; on posted papers the printed name stays without a link.
- The member's data download includes this feature's records even while it is off.

## Limits

- Real Zenodo, ORCID and Crossref calls are unproven. Integrity checks compare only manuscripts inside Agora.

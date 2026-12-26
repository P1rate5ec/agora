# publishing: write, post, review and (flagged) overlay journals

Files: `manuscripts.py` (drafts, versions, withdraw), `authors.py`, `deposits.py`, `doi.py`, `invitations.py` / `review.py` /
`rounds.py` / `coi.py` (peer review), `badges.py`, `integrity*.py`, `journals.py` / `submissions.py` (overlay journals),
`public.py` (public page), `views.py` (what screens show), `erasure.py` + `handlers.py` (account deletion).
Web: `web/src/app/(app)/publishing/`, public page `web/src/app/paper/[id]`.

**Nothing real is sent by default.** Zenodo, ORCID and Crossref sit behind client interfaces (`clients.py`). In dev and
tests they are in-memory fakes whose DOIs start with `10.5072/` (a prefix reserved for tests) and are marked `is_test`
everywhere. In any other environment an adapter that is not set up is simply absent: the screens say so, and nothing is
invented. Real adapters (`HttpZenodo`, `HttpOrcid`, `CrossrefDoi`) need `AGORA_PUBLISHING_REAL=1` plus credentials.

## What is real now
- **Contract tests** (`tests/publishing/test_clients_contract.py`): each adapter is exercised through `httpx.MockTransport`
  with request/response fixtures from the public docs (Zenodo deposit REST API incl. sandbox base URL; ORCID Member API
  v3.0 work and peer-review JSON with `Location` put-code; Crossref multipart `doMDUpload`). They pin path, method,
  headers, body, parsing and typed `ClientError`s (no secrets in messages). **UNVERIFIED LIVE**: no Zenodo/ORCID/Crossref
  account has been used; the fixtures are our reading of the docs, not recorded live traffic.
- **Crossref XML** is validated against the official Crossref 5.3.1 XSD (`tests/publishing/xsd/`, fetched from
  gitlab.com/crossref/schema; crossref.org itself and w3.org were blocked). JATS and MathML are replaced by two local
  stub schemas (`stub-*.xsd`), so `jats:abstract`/`mml:math` content is not validated. The XSD run found and fixed a real
  bug (`review_date` must not carry `media_type`). Crossref's own servers have not validated a deposit.
- **Local integrity screening** (`integrity*.py`, no outside service): text overlap of the latest version against other
  manuscripts in Agora (5-word shingles, character shingles for scripts without spaces, 128-permutation MinHash stored
  with the version, containment estimate, flag at 25%). Compared are posted versions and, for members of the group, the
  group's own texts. Unposted text and figures of any other group are left out of the comparison itself, so no match,
  score or count hints at them, for authors and journal editors alike (`integrity.RULES`; older stored reports are made
  again); duplicate figures (upload at `POST /manuscripts/{id}/figures`, 64-bit DCT perceptual hash via Pillow, only
  hashes stored, flag at Hamming distance <= 6, within the manuscript and across manuscripts); reference checks (DOI
  syntax, duplicate references, self-citation ratio by author surname and own works, flag above 30% with >= 5 refs; DOIs
  are never resolved). `GET /manuscripts/{id}/integrity` returns the report for group members; journal submission
  selection stores it in `PubSubmission.integrity` (`external` still reports `not_configured` for Crossref Similarity
  Check and paper-mill screening). Limits: only manuscripts inside Agora are compared (not the web), heavy image edits
  evade the hash, surname matching over- and under-counts self-citation. Output is advice for a human editor.

Posting a preprint is open publication, not a patent, not legal advice, not a peer-review guarantee.

## Flow
1. **Draft.** A group member creates a manuscript and saves versions (SHA-256 each; compare two, download `.md`/`.tex`).
   Drafts can be deleted by their creator or a listed author.
2. **Authors.** A list in order with CRediT roles, by hand or from the contribution ledger. Authors are group members when
   added; someone who leaves the group later stays an author and keeps access to this manuscript. An author can step down
   before posting.
3. **Ready, confirmed.** `ready` asks every author. A confirmation is for one exact version: a new version, author change
   or edited details puts the manuscript back to draft, all authors are asked again, and files prepared for another
   archive are cancelled. The page sends back the `approval` code it was given (text, details, author list), so a yes
   never counts for something changed meanwhile.
4. **Posted.** Zenodo (create, upload, metadata, publish) or a prepared package for arXiv / bioRxiv / medRxiv whose
   identifier an author reports back. The deposit runs after the request's commit as a side effect
   (`publishing.deposit`), each finished step is stored, so a retry continues instead of posting twice.
   Every version needs its own confirmations. Someone whose account was deleted cannot approve new text: their name stays
   on the versions they approved and is left out of later ones (`authors.listed_on`; a note names them).
   A posted paper cannot be deleted, only marked as withdrawn with a public reason.
5. **Review rounds.** Invite, accept or decline, private draft, structured review, author replies, `close-round`,
   `revision` (new version, next round, earlier reviewers are asked again). Unanswered invitations expire.
6. **Badges** with sealed evidence: `peer_reviewed`, `replicated` (missingpiece), `open_data` / `open_code` (a public,
   openly licensed ipregistry record of an author).
7. **Overlay journals** (`AGORA_FLAG_JOURNALS=1`, otherwise 404). An admin creates a journal and invites its board; people
   serve only after they accept. Opening needs an editor in chief, three members, all five policies and a well-formed
   ISSN; it pauses itself when one of these goes missing. A journal only ever gets a version that is posted: with an
   unposted revision a paper is not in the editors' list and cannot be sent, sent back or picked. Papers are sent by an author or picked by an editor, screened,
   decided with written reasons, revised and re-reviewed, agreed to by every author, then published.

Statuses: `draft, ready, preprint_posted, under_review, reviewed, accepted, published, withdrawn`.

## What reviewers are promised
- An anonymous reviewer's name and id are shown to nobody but the reviewer: not in reviews, lists, notifications, events,
  exports or badges. The group sees how many reviews are in, not who answered; aliases follow the order in which reviews
  arrive; only the day of a review is shown. Anonymity can be added later but never undone.
- What cannot be promised, and is said on the screen: whoever sent the invitation knows whom they asked, so with few
  reviewers they may guess; writing style can give someone away.
- Refusals are neutral. When a conflict of interest, a block or a safety hold is the reason, members read one and the
  same sentence. The exact reason goes to `publishing_coi_log`, for admins only, once per person and reason.
- Reviewers see each other's reviews only when the round is over.

## DOI policy
A DOI for a review or article is requested only when its page can be opened by anyone: the web address is a real https
address and the module is open to everyone (`doi.pages_are_public`). The page is `{web_url}/paper/{id}#review-{id}` or
`#article-{id}`. Otherwise `doi_status` is `none` and the screens say there is no DOI. Reviews are registered when their
round is over, because only then the page shows them. States: `none | test | pending | submitted | failed`.

## Routes (under /v1/publishing)
- Manuscripts: `POST/GET /manuscripts`, `GET/PATCH/DELETE /manuscripts/{id}`, `POST .../withdraw`, `.../versions`,
  `GET .../versions/{n}`, `.../versions/{n}/download`, `.../diff?old&new`, `POST .../authors/sync`, `.../authors/confirm`,
  `.../authors/step-down`, `.../ready`, `.../reopen`, `.../preprint`, `.../deposits/{d}/confirm`, `DELETE .../deposits/{d}`,
  `GET .../badges`, `POST .../badges/open`, `GET/POST .../figures`, `DELETE .../figures/{f}`, `GET .../integrity`.
  `GET /manuscripts/{id}` lists in `can` what the caller may do now; the screens show exactly that.
- Review: `GET .../reviewers/suggest`, `POST/GET .../invitations`, `DELETE .../invitations/{reviewer_id}`, `GET .../reviews`,
  `POST /reviews/{id}/responses`, `.../close-round`, `.../revision`; for the reviewer `GET /invitations/mine`,
  `/invitations/{id}`, `POST .../respond`, `GET .../manuscript`, `PUT .../draft`, `POST .../review`.
- Journals: `GET /admin/journals`, `POST/GET /journals`, `GET/PATCH /journals/{j}`, `POST .../board`, `.../board/answer`,
  `DELETE .../board/{user}`, `POST .../activate`, `GET .../candidates`, `GET/POST .../submissions`, `POST .../submit`,
  `GET .../submissions/{s}` (editor desk), `POST .../submissions/{s}/decision|consent|resubmit|withdraw|publish`,
  `GET /manuscripts/{id}/submissions`.
- No sign-in: `GET /public/papers/{id}` (404 until posted). Admin: `GET /admin/conflicts` (recorded in the staff audit).

## api.py
- `manuscript_status(db, manuscript_id) -> dict` ({} if unknown), `manuscript_facts(db, manuscript_id) -> dict`
- `export_user_data(db, user_id) -> dict`, `delete_user_data(db, user_id)`
- `on_late_side_effect(db, kind, payload)`: a deposit from before a long pause is not sent; the author can try again.
- `create_manuscript_shell(db, user_id, title, *, group_id, authors, source_kind, source_id, abstract="") -> dict | None`:
  draft in `group_id` (caller must be a member; `ledger_subject_id = source_id`); group members in `authors` become author
  rows, others are listed in the first version. Returns `{id, group_id, authors_added, authors_pending}`, None without a group. Used by Many Hands.

## Events
Published: `publishing.preprint_posted` {manuscript_id, doi, group_id}, `publishing.review_submitted` {manuscript_id,
review_id, doi, group_id, and `reviewer_id` for a signed review only}, `publishing.doi_registered`,
`publishing.journal_decision`, `publishing.article_published`. Consumed: `user.deleted`.

## Without other modules
Seal, ledger, missingpiece, ipregistry, matching and feed are optional: sealing is skipped, the author list is made by
hand, open badges need an address and a SHA-256, suggestions are empty, no post is made.

## Account deletion
Unposted authorships, drafts of reviews, open invitations and board seats go. On a posted paper the printed name stays
as part of the public record without a link to an account; reviews and replies stay as text by "Former member". Drafts
nobody can reach any more are removed.

## Still needs a human / unverified live
Real Zenodo/ORCID/Crossref calls (accounts, Crossref membership and prefix, journal ISSN), ORCID member credentials and
per-user ORCID permission, web-wide similarity and paper-mill screening. arXiv/bioRxiv identifiers are checked for form only.
Reminders run as job `publishing.review:send_reminders` (`agora/jobs.py`).

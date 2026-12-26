# moderation

One safety layer for chat, feed and Agora's own features: block, report, one moderator queue, content filter,
suspend/ban, appeals, rate limiting. Satisfies App Store guideline 1.2 (filter, report, block, contact info, minimum age 13 in the policy).

## Routes (`/v1/moderation`)
- `GET /policy` (public): rules summary, `contact_email` (`AGORA_SAFETY_CONTACT_EMAIL`, "" when unset), `contact_page` (the web contact page: use it when there is no address), `minimum_age: 18`.
- `POST /blocks/{user_id}`, `DELETE /blocks/{user_id}`, `GET /blocks`. Block mutes on Zulip (`set_muted`; Zulip has no per-pair block, Agora itself refuses DMs, requests and calls) and blocks on Mastodon (`SocialBridge.block`) through the side-effect outbox (`moderation.chat_block` / `moderation.feed_block`, state-based handlers in handlers.py, retried by the worker), publishes `moderation.blocked`. Suspend/ban queue `moderation.chat_deactivate` / `moderation.feed_suspend` the same way. `api.reconcile_engine_blocks(db)` (nightly, reconcile module) queues fixes where the engines disagree.
- `POST /reports` `{kind, target_id, reason, details, evidence_ids, target_user_id?}`. kinds: user, chat_message, feed_status, profile, group, agent, question, question_post, content (target `<module>:<key>:<row id>`, see Reportable), other. reasons: spam, harassment, hate, sexual, violence, self_harm, impersonation, scam, minor, other. 20/hour per user. For non-user kinds pass `target_user_id` so a moderator can act on the owner.
- Moderators: `GET /queue?status=open|assigned|resolved|pending` (the staff screen asks for `pending`: a report somebody took stays in the list), `GET /queue/{id}/content` (+ `parts`), `POST /queue/{id}/part {target_id}`, `POST /queue/{id}/assign`, `POST /queue/{id}/resolve {action: dismiss|warn|remove_content|suspend|ban, note}`, `GET /audit`, `POST /users/{id}/unban`, `GET /appeals`, `POST /appeals/{id}/decide {overturn, note}`.
- Staff (`staff_routes.py`): `GET /freeze`, `POST /users/{id}/freeze {reason}`, `POST /users/{id}/unfreeze {note}`; `POST /queue/{id}/keep {reason}`; admins: `GET /evidence`, `POST /evidence/{id}/read {reason, grant_id?}`, `POST /evidence/{id}/extend {days, reason}`. See below. `resolve` also takes `without_copy`.
- Users: `GET /me/actions` (adds `expires_at` for a freeze, `reason_category` from the linked report, `content` {kind, target_id} | null, `appeal` {id, status, decision_note} | null), `POST /actions/{action_id}/appeal` (one per action).
- Personal safety (`safety.py`, `safety_routes.py`; writes need `require_member_human`, no AI agents): `GET /mutes`, `POST|DELETE /mutes/{user_id}` (mirrors to chat `set_muted` and the feed's optional `mute`/`unmute`; a block keeps the chat mute and vice versa; publishes `moderation.muted`/`moderation.unmuted`); `GET /restricts`, `POST|DELETE /restricts/{user_id}` (silent: no event, no notification); `GET /muted-words`, `POST /muted-words {phrase, duration: 1d|7d|30d|forever}`, `DELETE /muted-words/{id}` (max 200, lower-cased, whole-word match; pushed to the feed engine with the optional `set_filters`); `GET|PUT /contact-prefs {allow: everyone|fields|groups|nobody, outside: filter|refuse}` (+ `limited` for younger members); `GET /reports/mine` (status received|in_review|resolved and outcome no_action|warning|content_removed|account_action; never moderator identities or notes). `GET /blocks` now also returns `display_name`.
- Younger members (passed the 13+ check, not 18+; `is_minor`, built only on `account.api.is_member/is_adult`): contact prefs default to `groups`; an adult can't request them unless they share a non-self-join group (discuss groups don't count) or are connected, whatever the member's own prefs.

## api.py
For the anonymous staff Launch figures only (`staffaudit/README.md`): `waiting(db)`: member ids, counts and times, never content.

`is_blocked(db, a, b) -> bool` (either direction), `blocked_ids(db, user_id) -> set[str]`, `requestable_ids(db, sender, targets) -> set[str]` (batch of `can_request(...)[0]` for lists and search, `batch.py`), `minor_ids(db, user_ids) -> set[str]` (batch of `is_minor`), `check_text(text) -> (allowed, reasons)`,
`allow_action(db, user_id, action, limit, per_seconds) -> bool` (records on success), `report(db, reporter_id, kind, target_id, reason, details="") -> report_id`, `system_report(db, kind, target_id, reason, details="", target_user_id=None) -> report_id` (source "system", no reporter: never in anyone's "my reports" or export),
`upheld_report_count(db, target_kind, target_ids) -> int` (resolved reports against those targets whose resolution is not "dismiss"; the agent passport's track record uses it instead of reading `moderation_reports`),
`export_user_data(db, user_id) -> dict` (now includes `safety`),
`muted_ids(db, uid) -> set`, `restricted_ids(db, uid) -> set`, `muted_words(db, uid) -> list[str]`, `text_is_muted(words, text) -> bool`,
`contact_prefs(db, uid) -> {allow, outside, limited}`, `can_request(db, sender, target) -> (bool, code)` (False: blocked | teen_protection | not_accepting; True: filtered | ok),
`check_image(user_id, data, surface)` (every picture upload, before it is stored; raises 400/503), `before_delete(db, kind, target_id, trigger="member_deleted", item=None)` (before a member's own content is deleted for good; never raises), `evidence_held_back(db, user_id) -> set[str]` (staffaudit),
`is_minor(db, uid) -> bool` (the one place this rule lives), `share_group(db, a, b)`, `teen_pair_allowed(db, a, b)`, `TEEN_MESSAGE`.

`check_name(name) -> str` (a name somebody chose, without invisible characters; 400 when it poses as Agora or its staff, `names.py`; used by profiles, groups, communities, AI agents), `plain_reasons(reasons) -> str` (the filter's reason codes as words: use it in every refusal), `new_account_cap(db, uid, action) -> int | None`.
For the staff "Today" screen: `second_person(db, viewer)`, `feature_work(db, admin)`, `safeguards(db)`.

## Reportable (`content.py`, one `reportable.py` per module)
Everything a member can write and somebody else can read is a `Surface` in the owning module's `reportable.py`: the table, its text
columns, who wrote it, and where needed how sealed text is read. From that one declaration the member can report it (kind `content`), staff
read it in the queue (`GET /queue/{id}/content`, each opening is logged), "Remove content" replaces the text with a mark, and a
granted appeal within 30 days puts it back from an encrypted copy that is deleted after that (job `moderation.purge_removed`).
Authors who wrote without a name stay unnamed to staff (moderation log included), and still get the notice and the appeal.
Several people may have written in one thing (a deal and its dispute, a paper and its figures). Text that is only shown inside something
else says so with `within`; a report on the whole shows staff those parts, each with its author, and `POST /queue/{id}/part` points
the report at one of them, so the decision, notice and appeal reach whoever wrote it (`parts.py`). A member's name is such a part of the
profile: removing it leaves "Member" until they choose another.
A removal clears every column in `text`. `wipe` narrows that ("trigger.evidence": only that key inside a dictionary) and `stays` must then say,
for each column left standing, why. `by` is the column a report's id is looked up in; use it when screens only have a member's or group's id.
A new table with member text needs an entry: `tests/moderation/test_reportable.py` fails until it is listed as a surface or in its
`NOT_SHOWN` with the reason, and `web/src/lib/__tests__/reportable.test.ts` fails until a screen offers `<ReportContent surface=...>`.
`waiting` in the same file lists the rows a feature leaves for staff; they show with count and age on the "Today" screen.

## New accounts (`newcomers.py`)
For the first `AGORA_NEW_ACCOUNT_HOURS` (72; 0 = off) actions that reach many people have a lower daily limit. `allow_action` applies it by
itself; safety actions (report, block, mute) are never slowed down.

## Events
Publishes: `moderation.blocked`/`moderation.unblocked` {blocker_id, blocked_id}, `user.banned` {user_id, kind: suspend|ban|freeze, action_id, by},
`user.unbanned` {user_id, by}, `moderation.content_removed` {kind, target_id, user_id} (the bridge queues the engine deletion in the side-effect outbox, retried until it succeeds), `moderation.report_created`, `notify` (warnings, decisions).
Consumes: `chat.message` {message_id, user_id, text}, `feed.status` {status_id, user_id, text} (failing text opens one auto report; only reason codes are stored, never the text), `user.deleted` {user_id} (drops blocks, mutes, restricts, muted words, contact prefs and rate events, detaches reporter from reports).

## Filter (`filter.py`, `textfold.py`, `wordlist.txt`)
Conservative tripwire: short seed wordlist (extend via `AGORA_MODERATION_WORDLIST`, any script), repeated links, repeated-text flooding, contact harvesting
(contact + "move to another app", or 2+ contact kinds; a lone email/phone is allowed). `set_classifier(fn)` plugs in an ML/LLM classifier; off by default.
Matching works in every script: case, accents encoded either way, full-width letters, invisible characters and look-alike letters do not
change a match; scripts without spaces need none around a word. Kept strict on purpose: accents and digits-for-letters are only ignored in
entries of two or more words, look-alikes are only read as Latin in a mixed word or in a text without real Cyrillic or Greek, and
initials ("K. Y. S.") never match. Muted words use the same comparison without look-alikes, and accents count.
Agora bans only direct incitement to violence and what the law forbids: keep new entries within that, and add the ordinary
sentences they could hit to `tests/moderation/test_filter_scripts.py`.

## Emergency freeze (`freeze.py`), off by default
One staff member pauses an account at once: no posting, messages or contact, signed out of Agora, chat and feed, posts and
profile hidden (messages already sent in chat stay). It ends by itself (job `moderation.expire_freezes`, every 5 minutes) and the account goes
back to its earlier status. The member is e-mailed the reason, the end and the appeal page. It also proposes a suspension: only a different
staff member's confirmation keeps the account closed. Personal AI agents that the freeze stopped are switched on again by the member.
Not possible: freezing an admin, oneself, an AI agent, or (for a moderator) anyone who did staff work in the last 90 days.
| Setting | Default | |
|---|---|---|
| `AGORA_STAFF_FREEZE` | `off` | `off`, `admin`, `moderator` (admins included) |
| `AGORA_STAFF_FREEZE_HOURS` | 72 | 1 to 168 |
| `AGORA_STAFF_FREEZE_PER_DAY` | 5 | per staff member, in 24 hours |
| `AGORA_STAFF_FREEZE_ALL_PER_DAY` | 20 | all moderators together; admins are not held up by it |
| `AGORA_STAFF_FREEZE_REPEAT_DAYS` | 7 | before the same person may freeze the same account again |

A confirmed suspension or ban replaces the freeze, and an open appeal against the freeze becomes the appeal against it. A freeze set
by an admin is lifted by an admin only, through `/unban` and appeals too.
Confirming an action in the queue means the same action: choosing "ban" on a proposed suspension is a new proposal.

## Kept evidence (`evidence.py`), off by default
`AGORA_EVIDENCE_HOLD=on` turns it on: only once the privacy page says that such a copy may be kept. While a serious report (`AGORA_EVIDENCE_REASONS`, default `minor,violence`) is open, a small encrypted copy is made before a moderator removes the
content, before the member deletes it (feed post, question, answer), before the chat filter hides a message, before the account is erased,
or when a moderator asks for it: the item, its time, and the account's name, e-mail and ids. Never the
reporter. It is deleted after `AGORA_EVIDENCE_DAYS` (30) by the job `moderation.purge_evidence`; an admin can
only move the end later, to a year at most. Reading takes an admin and a reason, goes through break-glass and is logged each time.
A member's own deletion always goes through: when the copy fails, it is logged and there is none.
**What the member is told:** keeping, approving and opening a copy are in their "who looked at my data" list (`GET /v1/staffaudit/me`), but for a
serious reason only once the copy has expired (`api.evidence_held_back`), so that somebody under investigation is not warned. Copies a
moderator keeps for another reason show at once. The staff log and the public counts are never held back.
Chat messages need a bridge with `get_message` or `messages_after`; otherwise the report and account are kept without the text.

## Known-image check (`imagescan.py`), off by default
`AGORA_IMAGE_SCAN=arachnid` with `AGORA_ARACHNID_USERNAME` / `AGORA_ARACHNID_PASSWORD` sends each uploaded picture to Arachnid Shield, which
compares it with known child sexual abuse material. A match is refused, kept encrypted as evidence and reported to staff as urgent; nobody is
suspended automatically and no screen shows the picture; until staff resolve the report that member cannot add other pictures. If the service does not answer: `AGORA_IMAGE_SCAN_ON_ERROR=hold` (default: refuse for now) or
`allow`. Tests use `FakeImageScanner`. Upload routes call `api.check_image` with the original bytes. A match is kept also while
`AGORA_EVIDENCE_HOLD` is off. Checked: profile pictures (avatars) and feed pictures. Not checked: figures in publishing, files attached in chat
and pictures uploaded in the feed engine's own screens; the API logs that once when it starts with the check on.

## Notes
- Suspend, ban and freeze all set `User.status="banned"` (core auth rejects it everywhere except `GET /me/actions` and `POST /actions/{id}/appeal`, which use `get_principal_allow_banned`); `ModAction.kind` keeps the difference and `prior_status` the status to go back to. Chat and feed follow through the account module.
- `remove_content` publishes an event; the bridge module deletes the message or post (retried until it succeeds).

## Third-pass audit fixes (N2, N11)
- `teen.py`: when an adult and a younger member "share a group" (only a lasting group the younger member chose, not
  created by the adult; either the younger member let the adult in, or the tenure path: the adult is not a gatekeeper
  (creator, admin, whoever let the younger member in), was not let in by one, is not connected to one, joined 14 days
  before the younger member, and 72 h passed; review safety #4). `api.may_reach(db, a, b)` (no block + that rule) is the one check for invites, interviews,
  AI rooms, paper rooms, secure messages and chat DMs. `api.blocked_by(db, user_id)`: who blocked this user.
- `reports.py`: a member's report is bound to its target by the server (user/profile/agent: that account; feed_status:
  the post's author from the feed engine; chat_message/group/other: none until a moderator sets `target_user_id` on
  resolve). The reporter's `target_user_id` is kept as `claimed_user_id`, never acted on. Staff cannot act (except
  dismiss) on a report they filed or that is about them. Suspend/ban: one staff member proposes (status
  `awaiting_second`, still listed in the default `open` queue), a different one confirms; only admins can
  confirm against an admin. The proposer and the confirmer cannot decide the appeal.

## Independent review fixes (safety)
- `staff_actions.py` (#3): direct staff ban/suspend/unban (`/v1/account/admin/users/{id}/ban|unban`,
  `/v1/moderation/users/{id}/unban`) are two-person: the first call proposes (status `awaiting_second`, a staff-sourced
  report in the queue), a different staff member confirms; only admins act on admins; proposals expire after 7 days.
  `api.staff_action(db, actor_id, actor_is_admin, user_id, action, reason)`.

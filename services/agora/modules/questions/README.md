# questions (Questions: Agora's open-questions forum)

A Reddit-style forum where members ask open-ended questions and others answer and discuss. Launch core (added by
The founder 2026-12-10). Members see it as **Questions**. Questions live in **communities** (`a/<slug>`, Agora's
subreddits): members request them, Agora staff approve them, and each has its own admins (the founder 2026-12-10).

## What it does
- Ask a question (title 10-200 chars, optional body up to 10,000) in one approved community (optional), tagged with
  up to 3 research fields and up to 5 tags.
  Audience `members` (every signed-in member), `connections` (the asker's connections) or `group` (one of the asker's
  groups). Audience and anonymity are fixed once asked (answers were written for that audience).
- Ask or answer **anonymously**: no name or id is shown to anyone else; moderators still see the real author when
  content is reported, and every safety rule uses the real author.
- Answers (top-level comments) and threaded replies up to depth 8 (a reply to a depth-8 post sits next to it).
  Replies are at most 2,000 chars. Up/down votes (one per member, never on your own), shown only as a net score.
- The asker can mark one answer as the accepted answer ("solved"); it is pinned on top whatever the sort.
- Follow a question (the asker follows automatically): notified of new answers. Replies notify the parent's author.
- Save a question for later (`saves.py`, `PUT /{id}/save {on}`, list with `GET /?scope=saved`): private to the member.
  No count anywhere, never visible to the author, no event or notification; 300/hour; in the export (`saved`) and
  erased with the account. Saving needs a question the member may see (else 404).
- Lists: sort `hot` (default; Reddit's formula, ranking.py), `new`, `top` and `controversial` (with `t` =
  day|week|month|year|all), `active`, `unanswered`. Scopes: `all`, `home` (questions in joined communities +
  questions tagged with the member's profile fields; `my_fields` is an alias), `following`, `saved`, `mine`, `group` (with
  `group_id`). Filters `c` (a community slug), `field` (a field slug or name), `tag`, `q` (every word in title or
  body). Comment sorts: `best` (Wilson lower bound,
  default), `top`, `new`, `old`, `controversial`.
- Communities (communities.py): a member requests one (address 3-40 lower-case letters, digits, single hyphens;
  reserved names refused; at most 3 waiting at once; 5 requests a week). It stays `pending`, seen only by the
  requester and staff, until staff approve or reject it with a note (the requester is notified). Staff can suspend
  an approved community: it and its questions vanish from lists and links (authors keep their own). The requester is
  its **owner**; owners and admins edit name, description, rules and fields, add admins (only members who joined and
  whom they may reach) and remove them (the owner steps down only by handing over to the longest-serving admin),
  remove or restore posts in it (never what staff removed) and ban members from asking, answering and voting there
  (they can still read). A ban is made from a post, so an anonymous writer is banned without the admins learning who
  they are; the ban list shows them as "Anonymous member".
  - **Unlinkable bans (audit P2-3, community_bans.py).** Each ban request gets a fresh `ban_id` (a handle,
    `questions_community_ban_handles`); the real ban row keyed by the member is never exposed. Banning from an
    anonymous post and then from a named post of the same person returns two different ids, both 201 with the same
    shape, and the list grows by one each time. The member stays banned while any live handle remains. Banning from
    an anonymous item whose writer is an admin (or yourself) also answers 201 with a handle, but the handle is inert
    and staff get a SYSTEM moderation report (no reporter: never in the acting admin's "my reports" or export, review H1); a NAMED item by an admin is still refused with 403 (nothing to hide there).
    Residual: a ban that works is observable by watching whether the person keeps posting, which is inherent to bans.
  - **Edits after approval (audit P2-8).** Once approved, a change of name, description or rules is stored in
    `pending_edit` and the approved text stays live until staff accept it (`POST /staff/communities/{slug}/review-edit`
    {approve, note}; queue `GET /staff/communities?status=edits`). Admins see `pending_edit` {name?, description?,
    rules?, at} on the community; members never do. Setting a field back to its live text withdraws that part of the
    waiting change (review L3). Fields (discovery tags) still apply at once.
  - **Admin abuse limits (audit P2-9).** Moderate, ban, unban and edit share the `admin` limit (300 an hour); ban and
    removal reasons go through `check_text`; a banned member gets at most one ban notice per community a day. Joining is open; member counts are public as on Reddit,
  who joined is not. `GET /communities` gives the member's own (joined, admin of, own requests in review), popular
  approved ones, their profile fields and tags, with question counts among what the viewer can see.
- Edit or delete your own question or post. **No edit history is kept** (OPSEC: an edited-out secret is gone). A
  deleted post leaves "[deleted]" if replies hang under it; a deleted question with other people's answers stays as
  a "[deleted]" page only those answerers can open; without such answers it is removed with its votes and follows.
  `moderation.api.before_delete` runs first (a sealed copy while a serious report is open, if the operator keeps them).

## Every script (`scripts.py`)
Tags, community addresses and field slugs fold accents on Latin and Greek letters ("génétique" = "genetique") and keep other alphabets; ASCII ones are unchanged, and old field links with accents still filter. A community address is 3 to 40 letters or digits (2 in Chinese, Japanese and Korean), one alphabet per word, and may not read the same as an existing or reserved one. Links encode it. "Similar questions" compares the shared word rules of `agora.core.embeddings`.

## Privacy and safety rules (rules.py, the one place they live)
- Every route needs a human who passed the age check (`require_member_human`); AI agents get 403.
- NAMED content by a 13-17 member is shown only to viewers the rule for younger members allows
  (`moderation.api.teen_pair_allowed`); younger members may read adults' content. ANONYMOUS content by a 13-17
  member is decided by age class only: adults never see it (whatever their connection or shared groups), other
  younger members do (see below). Answering or replying needs
  `moderation.api.may_reach` with the question's author and with the parent's author, since both are notified.
- Blocks hide both ways; mutes and muted words hide for the member who set them (lists; a direct link still opens).
  Banned, suspended, deactivated and deleted authors disappear for everyone else.
- **Anonymous content and blocks/mutes (audit P2-2, P2-10).** The rule: *whether a viewer sees an anonymous question
  or post never depends on the viewer's relationship to its real author.* Reasoning: blocks and mutes are silent,
  cheap and reversible, so if they filtered anonymous content a reader could mute a suspect, reload, and learn who
  wrote it (the same for "can reply" flags, counts, search, similar, community counts and notifications, which all go
  through `Viewer.sees_question` / `sees_post`). So for anonymous items only the author's account state, the teen rule
  by age class only, the audience and the viewer's muted *words* apply.
  - **Teen rule on anonymous content (review 2, finding 1).** `teen_pair_allowed` rests on a connection or a shared
    group the younger member chose, and the viewer can end either at will (`DELETE /v1/requests/connections/{id}`,
    leaving the group). An adult connected to several younger members could drop one, reload and see which anonymous
    posts vanished: that named the author. So `Viewer.teen_ok` ignores relations for anonymous content: an adult
    never sees a younger member's anonymous question, answer or reply (lists, page, tree, similar, search,
    community counts, notifications, votes and reports all go through it); younger members see each other's.
    Residuals: counters stay global (C1), so an adult may see an `answer_count` higher than the answers shown when a
    younger member answered anonymously (the same for every adult, and only younger members who may reach a NAMED
    asker can answer them at all, a write-time check); and a younger member who later confirms 18+ makes all their
    earlier anonymous posts visible to adults at the same moment (a change by the author, not the viewer). A block must still stop contact,
  so it is enforced at **write time** instead of read time:
  - Answering or replying to a NAMED author you may not reach (`moderation.api.may_reach`) is refused (403), as before.
  - Answering or replying to an ANONYMOUS author you may not reach (block either way, teen rule) is accepted exactly
    like any other post (refusing would reveal who the anonymous author is), but the post is **shadowed** for that
    person (`questions_posts.shadow_for`): they never see it or its replies (a reply inherits its parent's shadow
    list; a deleted shadowed post never turns into a "[deleted]" placeholder for them), and are never notified.
    Everyone else sees it normally. Mutes never shadow: a mute only filters the muter's reading of NAMED content.
  - **No oracle (review C1, shadow.py).** `answer_count`, `last_activity_at`, the `active` sort, the `unanswered`
    filter, similar, search, notifications to third parties, edit/delete answers, export and moderation views are
    exactly the same whether or not a post is shadowed, for the writer and for every third party. Only the shadowed
    person's own rendering differs, and it is self-consistent: their `answer_count` leaves out visible answers hidden
    from them, their `last_activity_at` ignores the moment a hidden post was written, and their `active`/`unanswered`
    lists use those corrected values. Residual: someone who compares the shadowed person's view with another account's
    view of the same thread learns that a hidden post exists; that is inherent to any write-time shadow.
  - A deactivated author's ANONYMOUS content stays up (review L10; it vanishing at the moment of deactivation would
    link it to the account). Named content of deactivated authors and all content of banned, suspended or deleted
    authors disappears. Erasure removes the member's id from every `shadow_for` list.
  - The shadow list is fixed when the post is written. Blocking someone later never makes an anonymous post vanish
    (that would be the oracle again); new posts from them are shadowed from then on.
  - `can.reply` / `can.answer` on anonymous items are the same for every viewer who can see them.
  - Follower notifications about anonymous answers are sent by the same author-independent rule (they never name or
    quote the writer). An anonymous question cannot have audience `connections` (400): visibility
    would follow the current connection list, so a reader who removes one connection and reloads would see which
    anonymous question vanished, which names the asker (review 2). Anonymous is allowed for `members` and `group`.
- Moderation: free-speech haven. Text goes through `moderation.api.check_text` (spam, contact harvesting, legal-floor
  word list). Members report through `POST /{id}/report` and `POST /posts/{id}/report` (only what they can see;
  kinds `question` and `question_post`, bound to the real author on the server). Moderators can only remove or
  restore (`POST /staff/{question|post}/{id}`, reason required, staff-audited); the author still sees their removed
  item with the reason.
- Nothing here is sent to an AI model or embedded; search is plain word matching. No view counts, no read receipts.
- Notifications never quote the post or name its writer (push can show on a lock screen): title only.
- Rate limits per member per hour: 10 questions, 60 answers/replies, 60 edits, 300 votes, 300 follows, 120 joins,
  300 admin actions; 5 community requests a week.

## Routes (`/v1/questions`)
`GET ""` (?scope, sort, t, c, field, tag, q, group_id, cursor, limit<=50) -> `{items: [brief], next_cursor}` (+
`needs_fields` when `home` has nothing to show) · `POST ""` {..., community?} -> 201 full ·
Communities (community_routes.py): `GET /communities` -> {home, popular, fields, tags} · `POST /communities` {slug,
name, description, rules, fields} -> 201 community · `GET|PATCH /communities/{slug}` · `PUT /communities/{slug}/join
{on}` -> {slug, joined, members} · `POST /communities/{slug}/admins {user_id}` · `DELETE /communities/{slug}/admins/
{user_id}` · `POST /communities/{slug}/moderate {kind, target_id, removed, reason}` · `GET|POST /communities/{slug}/
bans` ({kind, target_id, reason}) · `DELETE /communities/{slug}/bans/{ban_id}` · staff (moderator role, audited):
`GET /staff/communities?status=pending|approved|rejected|suspended|edits`, `POST /staff/communities/{slug}/review
{approve, note}`, `POST /staff/communities/{slug}/review-edit {approve, note}`, `POST /staff/communities/{slug}/suspend {on, note}` ·
`GET /topics` (older shape) · `GET /similar?title=` -> `{items: [{id, title, answer_count, answered}]}` ·
`GET /{id}?sort=` full · `PATCH /{id}` {title, body, fields, tags} · `DELETE /{id}` · `POST /{id}/close {on}` ·
`POST /{id}/posts` {body, parent_id?, kind: answer|reply, anonymous?} -> full + `post_id` (`anonymous` left out: anonymous when the member asked the question anonymously or already posted in the thread that way; the full question carries `reply_anonymous`: `asker`|`replied`|null for the viewer) · `PATCH /posts/{id}` {body} ·
`DELETE /posts/{id}` · `PUT /{id}/vote` and `PUT /posts/{id}/vote` {value: -1|0|1} -> {target_id, score, my_vote} ·
`PUT /{id}/accept` {post_id|null} · `PUT /{id}/follow` {on} · `PUT /{id}/save` {on} -> `{question_id, saved}` · `POST /{id}/report`, `POST /posts/{id}/report`
{reason, details} · staff: `GET|POST /staff/{question|post}/{id}`.

Community: `slug, name, description, fields, status, members, joined, questions, role (owner|admin|null),
from_profile, review_note (requester, while not approved)`; the single view adds `rules, created_at, banned` and,
for admins, `admins [{user_id, role, display_name}]`.

Brief: `id, title, excerpt, has_code, fields, community {slug, name}|null, communities (same, as a list; older clients), tags, audience, group {id, name}|null, anonymous,
author {user_id|null, display_name, anonymous, mine, career_stage?, fields?, flair?}, status (open|closed|removed|deleted),
answer_count, score, answered, created_at, last_activity_at, edited_at, my_vote, following, saved, mine, removed_reason`.
`excerpt` is prose only (240 chars max, cut on a word boundary with an ellipsis): fenced code blocks are left out, inline code keeps its text without backticks. `has_code` is true when the body has a fenced block; a code-only body gives `excerpt: ""` + `has_code: true` (web renders a code marker). Search snippets use the same excerpt.
Full adds `body, accepted_post_id, comment_sort, answers [post], replies [post] (on the question itself), can {answer,
reply, edit, close, delete, vote, accept, follow, save, moderate}` (moderate = the viewer is an admin of its community). Post: `id, kind, parent_id, depth, body, status
(visible|removed|deleted), author|null, score, my_vote, accepted, created_at, edited_at, mine, removed_reason,
can {reply, edit, delete, vote, accept, moderate}, replies [post]`. `flair` comes from Radiants
(`reputation.api.flair_for(db, user_ids, viewer_id)`, lazily; none when that is missing) and never on anonymous posts.

## api.py
For the anonymous staff Launch figures only (`staffaudit/README.md`): `writing_times(db)`: member ids, counts and times, never content.

`search_questions(db, viewer_id, text, limit)` (search module's `questions` type), `author_of(db, kind, id)`
(moderation report binding), `communities_of(db, user_id)` -> [{slug, name, fields}] (approved communities a member
joined; a discovery signal for matching, never a public member list), `export_user_data`, `delete_user_data`
(also leaves communities and hands an owner's community to the next admin).

## Events
Consumes `user.deleted` (erasure). Publishes, for Radiants (Agora's karma):
- `questions.vote_changed` {target_kind question|post, target_id, question_id, author_id (null when the target is
  anonymous), voter_id (in-process only, never stored), value, previous, anonymous, group_id, community}, only when a
  vote actually changes.
- `questions.status_changed` {target_kind, target_id, status removed|visible, removed_by staff|community}.
Notification kinds: `questions.answer`, `questions.reply`, `questions.accepted`, `questions.community`.

## Tables
`questions_questions`, `questions_posts`, `questions_votes`, `questions_follows`, `questions_saves`, `questions_community_joins`,
`questions_communities`, `questions_community_roles`, `questions_community_bans` (migration 611a8323bde3);
`questions_posts.shadow_for` (b7d2e9a4c1f0); `questions_community_ban_handles` and
`questions_communities.pending_edit` (c8e3f1a5d2b9); handles for bans made before them, id = the ban's id, `source_kind` legacy
(e7c3a9d5b1f2, review M1; `community_bans.adopt_legacy` also adopts any such row on the next list, ban or unban).

## Not done yet
Lists scan at most 3,000 rows per request (fine at launch scale; add a search index later). No images or code
attachments in posts (plain text with line breaks; the web app renders code blocks in backticks). Karma and rank
flair belong to the reputation module (Radiants), which subscribes to the events above.

## Lists in batches
`Viewer.prefetch` loads each scanned batch's authors at once (status, reachability, age class) and, for the page shown,
their author cards (`profile.api.visible_cards`) and rank flair (`reputation.api.flair_for`, batched in
`reputation/flairs.py`). Connections-only questions read the viewer's own connections once.

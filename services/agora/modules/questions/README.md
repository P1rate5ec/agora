# questions (Questions: Agora's open-questions forum)

A Reddit-style forum where members ask open-ended questions and others answer and discuss. Launch core (added by
the founder 2026-12-10). Members see it as **Questions**; communities are research fields shown as `a/<slug>`.

## What it does
- Ask a question (title 10-200 chars, optional body up to 10,000) in up to 3 fields (communities) with up to 5 tags.
  Audience `members` (every signed-in member), `connections` (the asker's connections) or `group` (one of the asker's
  groups). Audience and anonymity are fixed once asked (answers were written for that audience).
- Ask or answer **anonymously**: no name or id is shown to anyone else; moderators still see the real author when
  content is reported, and every safety rule uses the real author.
- Answers (top-level comments) and threaded replies up to depth 8 (a reply to a depth-8 post sits next to it).
  Replies are at most 2,000 chars. Up/down votes (one per member, never on your own), shown only as a net score.
- The asker can mark one answer as the accepted answer ("solved"); it is pinned on top whatever the sort.
- Follow a question (the asker follows automatically): notified of new answers. Replies notify the parent's author.
- Lists: sort `hot` (default; Reddit's formula, ranking.py), `new`, `top` and `controversial` (with `t` =
  day|week|month|year|all), `active`, `unanswered`. Scopes: `all`, `home` (joined communities + the member's
  profile fields; `my_fields` is an alias), `following`, `mine`, `group` (with `group_id`). Filters `field` (a
  community slug or name), `tag`, `q` (every word in title or body). Comment sorts: `best` (Wilson lower bound,
  default), `top`, `new`, `old`, `controversial`.
- Communities: join or leave any field's community; `GET /communities` gives the home list, popular ones and tags,
  with question counts among what the viewer can see. Who joined is never shown, and neither are member counts.
- Edit or delete your own question or post. **No edit history is kept** (OPSEC: an edited-out secret is gone). A
  deleted post leaves "[deleted]" if replies hang under it; a deleted question with other people's answers stays as
  a "[deleted]" page only those answerers can open; without such answers it is removed with its votes and follows.

## Privacy and safety rules (rules.py, the one place they live)
- Every route needs a human who passed the age check (`require_member_human`); AI agents get 403.
- Content by a 13-17 member is shown only to viewers the rule for younger members allows
  (`moderation.api.teen_pair_allowed`); younger members may read adults' content. Answering or replying needs
  `moderation.api.may_reach` with the question's author and with the parent's author, since both are notified.
- Blocks hide both ways; mutes and muted words hide for the member who set them (lists; a direct link still opens).
  Banned, suspended, deactivated and deleted authors disappear for everyone else.
- Moderation: free-speech haven. Text goes through `moderation.api.check_text` (spam, contact harvesting, legal-floor
  word list). Members report through `POST /{id}/report` and `POST /posts/{id}/report` (only what they can see;
  kinds `question` and `question_post`, bound to the real author on the server). Moderators can only remove or
  restore (`POST /staff/{question|post}/{id}`, reason required, staff-audited); the author still sees their removed
  item with the reason.
- Nothing here is sent to an AI model or embedded; search is plain word matching. No view counts, no read receipts.
- Notifications never quote the post or name its writer (push can show on a lock screen): title only.
- Rate limits per member per hour: 10 questions, 60 answers/replies, 60 edits, 300 votes, 300 follows, 120 joins.

## Routes (`/v1/questions`)
`GET ""` (?scope, sort, t, field, tag, q, group_id, cursor, limit<=50) -> `{items: [brief], next_cursor}` (+ `needs_fields`
when `home` has nothing to show) · `POST ""` -> 201 full · `GET /communities` · `PUT /communities/{slug}/join {on}` ·
`GET /topics` (older shape) · `GET /similar?title=` -> `{items: [{id, title, answer_count, answered}]}` ·
`GET /{id}?sort=` full · `PATCH /{id}` {title, body, fields, tags} · `DELETE /{id}` · `POST /{id}/close {on}` ·
`POST /{id}/posts` {body, parent_id?, kind: answer|reply, anonymous} -> full + `post_id` · `PATCH /posts/{id}` {body} ·
`DELETE /posts/{id}` · `PUT /{id}/vote` and `PUT /posts/{id}/vote` {value: -1|0|1} -> {target_id, score, my_vote} ·
`PUT /{id}/accept` {post_id|null} · `PUT /{id}/follow` {on} · `POST /{id}/report`, `POST /posts/{id}/report`
{reason, details} · staff: `GET|POST /staff/{question|post}/{id}`.

Brief: `id, title, excerpt, fields, communities [{slug, name}], tags, audience, group {id, name}|null, anonymous,
author {user_id|null, display_name, anonymous, mine, career_stage?, fields?}, status (open|closed|removed|deleted),
answer_count, score, answered, created_at, last_activity_at, edited_at, my_vote, following, mine, removed_reason`.
Full adds `body, accepted_post_id, comment_sort, answers [post], replies [post] (on the question itself), can {answer,
reply, edit, close, delete, vote, accept, follow}`. Post: `id, kind, parent_id, depth, body, status
(visible|removed|deleted), author|null, score, my_vote, accepted, created_at, edited_at, mine, removed_reason,
can {reply, edit, delete, vote, accept}, replies [post]`.

## api.py
`search_questions(db, viewer_id, text, limit)` (search module's `questions` type), `author_of(db, kind, id)`
(moderation report binding), `export_user_data`, `delete_user_data`.

## Events
Consumes `user.deleted` (erasure). Publishes none. Notification kinds: `questions.answer`, `questions.reply`,
`questions.accepted`.

## Tables
`questions_questions`, `questions_posts`, `questions_votes`, `questions_follows`, `questions_community_joins`.

## Not done yet
Lists scan at most 3,000 rows per request (fine at launch scale; add a search index later). No images or code
attachments in posts (plain text with line breaks; the web app renders code blocks in backticks). No awards/karma.

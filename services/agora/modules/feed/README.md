# feed

Agora's layer on top of Mastodon (clients call Mastodon directly for posting and the plain timeline). Everything goes through `get_social_bridge()`.

## Routes (`/v1/feed`)
- `GET /home` chronological Mastodon home timeline, enriched (`author` = Agora user id + display profile, `discuss_group_id`, set only when the viewer is a member), blocked and muted users, authors who may not be reached (banned, deactivated, deleted, held, never checked) and posts with the viewer's muted words (`moderation.api.muted_words`) removed for that viewer only. Author cards come from one batch per page (`profile.api.visible_cards`), never a query per post. Members without a linked feed get `{items: [], feed_linked: false}` (not an error); otherwise `feed_linked: true`. Same for `/for-you`.
- `GET /for-you` (and `POST /for-you` `{limit, seen: [status ids]}`): the For you list. Which ranker answers is the
  server setting `AGORA_FEED_FOR_YOU`:
  - `classic` (default): the launch ranker in `ranking.py` (similarity to the research fingerprint, recency,
    engagement, in-network; safety filters; author diversity).
  - `personal`: the pipeline in `foryou/` (design, privacy rules and what X's published code contributed:
    `docs/feed/for-you-design.md`). Candidates from the member's timeline, the public-post index (nearest to their
    research profile; posts by connections and group-mates) and the public timeline; admission rules (`pipeline._admit`:
    audience, blocks both ways, mutes, muted words, banned/unknown authors, the younger-member rules, authors who
    opted out, age); score = sum(weight x signal) with signals `answers`, `asks`, `match`, `topic`, `taste`, `follow`,
    `tie`, `field`, `fresh`, `discussion` (`params.py` holds every number); multipliers (out of network, seen, show
    less, author repeat, same topic); every post not read with the member's own engine token is re-read with it
    before it is shown. Each item carries `why` `{lead, source, reasons: [{code, share, fields?, tie?}],
    adjustments: [{code, factor}]}`; the answer also carries `ranker`, `personalized`, `cold_start`. The `seen` list
    comes from the browser tab, only lowers rank, and is neither stored nor logged (hence the POST body).
- Paging (`paging.py`): `GET /home?limit=&max_id=` and `GET /for-you?limit=&max_id=` (or `POST /for-you`
  `{limit, seen, max_id}`) answer `{items, feed_linked, next_max_id}` (the not-linked empty state `{items: [], feed_linked: false}` has no `next_max_id`: treat missing as null); pass `next_max_id` back as `max_id`, `null` =
  the end. `limit` 1-40 (the engine's page size). Home hands `max_id` to the engine as its own cursor (the last raw
  item's `timeline_id` or `id`, taken before Agora hides blocked/muted posts, so nothing is skipped; a page may come
  back with fewer items, even none, while `next_max_id` is still set; the end is one empty page). For you: the first
  page ranks once and keeps the ranked ids with score/why (never post text) in `feed_foryou_snapshots` (one row per
  member, replaced by each first page, deleted after the last page, expires after 15 minutes); `max_id` =
  `fy1.<snapshot>.<offset>`. Later pages are re-read with the member's own token and filtered again (blocks, mutes,
  muted words, deleted posts). An unknown, foreign or expired cursor: 410 `{detail: {code: "cursor_expired"}}`;
  the web reloads from the first page. `GET /bookmarks?limit&max_id` pages like Home: `limit` 1-50 (default 20; above the engine's 40 per call the feed asks twice), answer `{items, feed_linked, next_max_id}`, pass `next_max_id` back as `max_id`, null = the end. The cursor is the engine's own bookmark id, which it sends only in its `Link` header: the bridge's `bookmarks()` returns a list carrying `next_max_id`, and a bridge that returns a plain list (the stand-in) gives no cursor, so a single page.
- Who may be suggested (`suggest.py`, and `foryou/pipeline._admit` for the personal ranker): a post from someone the viewer does not follow is left out when its author switched "suggest my public posts" off or is a younger member. It applies to both rankers, to later For you pages and to the discussions in `GET /suggestions`. The classic ranker (`classic.py`) also uses no research profile while `personalize` is off and never embeds followers-only text.
- `GET /for-you/about` every signal with its weight, every adjustment, and what is never used.
- `GET|PUT /preferences` `{home_default: following|for_you, personalize, learn_from_activity, recommendable}` plus
  read-only `recommendable_locked` (younger members are never suggested), `ranker`, `signals` (row counts by kind).
  Switching `learn_from_activity` off deletes the liked/saved rows. Humans only to change.
- `POST|DELETE /posts/{id}/feedback` `{kind: less|more}` "Show less / more like this": private, the author is never
  told, nothing is written to the feed engine. `less` also hides that post. 300/hour. `DELETE /signals` forgets all.
- `GET /suggestions` `{people, groups}` (people via `matching.api.search_people(..., viewer_id=)`, muted people and younger-member/adult pairs without a shared group left out; open "discuss" groups the viewer is not in, each with the `status_id` to join through `POST /posts/{status_id}/discuss`).
- `GET /following?user_ids=a,b,c` (<= 100) `{following: {user_id: bool}}` and `GET /follow/{user_id}`
  `{user_id, following}`: "do I follow X", through `profile.api.viewer_follows` (one engine read per request).
- `GET /users/{user_id}/posts?limit=1-40&max_id=` (`userposts.py`) one member's posts, newest first, as
  `{items, feed_linked, muted, next_max_id}` (same item shape and cursor rule as `/home`; `next_max_id` is the last
  status id, null at the end). Candidates from Agora's index `feed_posts` (posts written in Agora and posts the
  engine webhook reported), each page re-read with the viewer's own token so the engine decides the audience. 404
  when the viewer may not see that member (`profile.api.visible_profile` None, block either way, teen rule via
  `moderation.api.may_reach`, removed account). Muted by the viewer: `{items: [], muted: true}`.
- `POST|DELETE /follow/{user_id}` follow / unfollow via Mastodon; publishes `feed.followed {follower_id, followee_id}`. Humans only.
- `POST /posts/{status_id}/discuss` create or return the post's discuss group (`kind="discuss"`), posts the link into it; a non-member who calls it joins.
- `POST /groups/{group_id}/share-summary` `{text, visibility}` member only; posts to the feed as the user; publishes `feed.summary_shared`.
- Home interactions (`interactions.py`, all with the member's own engine token, so the feed engine enforces who may
  see what; Agora's own rules fail closed: a block either way is a 404, the teen-pair rule stops replies, a moderation
  error is a 500, never an allow):
  - `POST /posts` `{text (0-500), visibility: public|unlisted|private|direct, media_ids (<=4), spoiler_text (<=200),
    sensitive}`: text may be empty only with photos. 60 posts/hour. Returns `{status_id, visibility, in_reply_to,
    status}`; `status` is the new post as its author sees it (null if reading it back failed). The engine adds posts
    to timelines in a background job, so the app shows `status` at once instead of waiting for `/home` to catch up.
  - `POST /posts/{id}/replies` same body; `visibility` defaults to the parent's and is clamped so a reply never reaches
    further than the post it answers. 60 replies/hour. Publishes `feed.status` and `feed.replied`.
  - `GET /posts/{id}` `{status, ancestors, descendants}` (the conversation), blocked/muted authors removed.
  - `DELETE /posts/{id}` own posts only (403 otherwise); removes the index row; publishes `feed.deleted`. `moderation.api.before_delete` runs first.
  - `POST|DELETE /posts/{id}/like`, `/repost` (body `{visibility}`; only public/unlisted posts), `/bookmark`: return
    `{status_id, favourited, reblogged, bookmarked, favourites, reblogs, replies}`. 600 likes+reposts/hour.
  - `GET /bookmarks` the member's saved posts (private: the author is not told).
  - `POST /media` multipart `file` + `alt` (required): JPEG/PNG/WebP/GIF <= 8 MB, <= 40 MP. `media.py` rebuilds the
    image from its pixels (no EXIF/GPS/XMP/ICC/comments/PNG text), keeps it upright, and sends it as `photo.<ext>`
    (the member's file name never leaves Agora). 60/hour. `moderation.api.check_image` sees the original bytes first.
    Known pictures get 400; 503 while the check is on and cannot answer (moderation README, off by default).
  - `/home` and `/for-you` items carry the viewer's own `favourited/reblogged/bookmarked` (filled through
    `statuses_as` when the list was read without their token), `mine`, `visibility`, `spoiler_text`, `media`
    (`{id, type, url, preview_url, description}`), `in_reply_to_id`, and for reposts `boosted_by` + `timeline_id`.
  - Bridge methods used (optional, via getattr): `status_as`, `statuses_as`, `context`, `favourite`, `reblog`,
    `bookmark`, `bookmarks`, `upload_media`, `post_rich`. Verified against a real feed engine:
    `tests/live/test_feed_interactions_live.py`; browser walk: `web/e2e/home-social.live.mjs`.
- Dead Ends board: `POST /dead-ends`, `GET /dead-ends?q=&method=`, `GET|PATCH|DELETE /dead-ends/{id}`. Visibility `private` (author + connections via `requests.api.connections_of`) or `public`; search is by text embedding and method tag; blocked authors hidden.

## api.py
For the anonymous staff Launch figures only (`staffaudit/README.md`): `posting_times(db)`: member ids, counts and times, never content.

`index_status(db, status) -> FeedPost | None` (only public and quiet-public text gets an embedding), `rank_for_you(db, user_id, limit=40, weights=None) -> list[dict]` (the classic ranker), `export_user_data(db, user_id) -> dict` (includes `for_you`: preferences and feedback rows), `delete_user_data(db, user_id)`.

## Tables added
`feed_foryou_snapshots` (see Paging).

## Vectors (`vectors.py`)
A text without words (emoji only) stores no vector, and a dead-end search without a word returns an empty list. `embed_sig` says how each stored vector was made (word rules or model); job `feed.reembed_stale` (every minute, 100 rows) rebuilds the others once. Until then nothing compares such a row: For you embeds it again on the spot, "show more/less" skips it, dead-end search lists it unscored. Older plain-ASCII vectors are only marked, and only under the word-hashing embedder. api.py also offers `reembed_stale(db, limit)`.

## Events
Consumes `feed.status {status_id, account_id, text, created_at, visibility}` (indexes with an embedding) and `user.deleted {user_id}` (erases posts and dead ends). Publishes `feed.followed`, `feed.summary_shared`, `feed.posted`, `feed.replied`, `feed.deleted`.

## Tables
`feed_posts`, `feed_discussions`, `feed_dead_ends`, `feed_preferences`, `feed_signals` (a member's private For you feedback: capped at 300 rows, ignored after 180 days).

## Stubbed / not done
The `personal` For you ranker is tested only against the stand-in engine and the stand-in embedding model; its weights are reasoned defaults, not measured. Community Notes are not built. Post editing and scheduled posts are not offered (the audit plan allows edit only with defined audit semantics). Likes and reposts notify the author through the bridge poller (no post text in them); replies arrive as mentions. Nothing publishes `feed.status` yet (needs the bridge's Mastodon webhook/stream); until then For You embeds candidate text on the fly. Engagement counts come from the live bridge status, not stored.

## Mentions of younger members (review safety #1)
`create_post` and `share_summary` pass the text through `mentions.guard_mentions`: a mention of a member the author may not reach (teen rule or a block) has its "@" replaced by the full-width "＠", so the feed engine does not notify or link it. Nothing tells the author which. Lookup failure: every mention is defused (fail closed). No younger member on the feed: no lookup.

## Expired or revoked member token (Kimi M9)
Only a refusal of a call made with the member's OWN token counts (the bridge raises `MemberTokenRejected`; review M4): admin-token, app-token and chat-engine refusals never mark anyone. The first refusal is a strike (503 `{code: "feed_retry"}`, Retry-After 5, the link and token stay); it is confirmed by the bridge's `verify_member_token` (401 = dead) or by a second consecutive refusal (a successful call clears the strike). A confirmed refusal, or no stored token, marks `feed_link_state.needs_reconnect`, drops the stored token and stops all feed calls for that member (`reconnect.py`, `@reconnect.guarded` on the routes, For you included). Reads (`/home`, `/bookmarks`, `/for-you`) answer 200 `{items: [], feed_linked: false}`; writes answer 409 `{code: "feed_reconnect", feed_linked: false}`; the safety actions (delete your post, unfollow, unlike, unrepost, unbookmark) answer the same 409 with a detail that tells the member to reconnect or report the post so staff take it down. Event `account.feed_linked` clears the mark. 5xx and timeouts change nothing. The row is upserted (no race) and is exported (`link_state`) and erased with the account (review L4).

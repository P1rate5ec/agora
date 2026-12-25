# search

One search box for members: people, groups, posts, papers and the member's own chats. No tables of its own.

## Route (`/v1/search`)
`GET /search?q=&type=all|people|groups|posts|papers|messages&limit=1..50` (MemberHuman: humans who passed the age check;
AI agents get 403). Rate limited to 60 searches a minute per member (moderation's `allow_action` when present, else the
core in-process limiter); 429 above. People searches (type `people`, or the people part of `all`) also count against
`limits.PEOPLE_PER_MINUTE` (20) a minute on the app's shared core limiter (Redis when configured; keys are HMACs of the
member id) and `limits.PEOPLE_PER_DAY` (400) a day (moderation's DB window): over either, type `people` answers 429
and type `all` lists `people` under `unavailable`. In production the daily count failing closes people search
(429) instead of leaving it uncapped. A member who turned "appear in search" off (account privacy setting, default
on) is never a people result, by name, profile text or e-mail address. Blocks, the contact rule and that setting fail
closed: when one cannot be read, `people` is listed under `unavailable`; a safety module that does not import makes
the source unavailable in production.
Response: `{query, type, results: [{type, id, title, snippet, url, score, ...}], counts: {type: n}, totals: {type: {count, more}}, unavailable: {type: reason}}`.
`counts` = how many results of that type are in `results`. `totals` = how many match, not limited by the per-type
limit: exact up to 100 for groups, posts, questions, papers and messages (`more: true` = "100+"; each source also
reads a bounded candidate set, so `more` means "at least"); people are bucketed at 20 (`{count: 20, more: true}` =
"20+", the people search's own cap), so a count never tells more about the member list than a result page. A type in
`unavailable` has no `totals` entry.
Queries shorter than 3 characters return nothing (pen test #3), except a single two-letter word, which finds only members whose shown name has that exact whole word ("Li", "Wu"; people only, no prefix, profile-text or meaning-based matching; review L2). At most `people.MAX_PEOPLE` (20) people per query,
whatever `limit` says; there is no paging past it. With `type=all` each type gives at most 5 results, merged by score.
`url` is a web route (`/profile/{id}`, `/chats/{group_id}`, `/chats`, `/home?status={id}`), except papers (`https://doi.org/...`
or the source's URL). Snippets are plain text; clients escape them. Extras: groups `member`, `state`, papers `year`, `doi`, `mine`.

## Keyword matching (`keyword.py`)
People, groups, the feed index and papers are matched inside the database: every word of the query (at most 8) must be
in the searched text, in any order, ignoring case and accents. On Postgres with pg_trgm a word of four letters or more
also matches a likely typo of a word (`protien foldng` finds protein folding); SQLite (tests, small development
stacks) matches without typo tolerance. When no word has three letters the query is matched as typed, so punctuation
never shortens a query. Ranking: the words in the title first, then full-text rank with the `simple` configuration (no
language-specific stemming), then nearness. Migration `981d4291d57e` creates `unaccent`, `pg_trgm` (trusted extensions,
skipped with a warning where the database role may not create them), the `agora_fold` function and one trigram index per
searched table; `keyword.py` checks what exists. The indexed expressions and `keyword.joined` must stay identical
(tested with EXPLAIN). Questions and chat messages are searched by their own modules.

## Short queries and every script
Queries need 3 characters, except two Chinese, Japanese or Korean characters, which search everything, and a two-letter word, which matches whole words of names only. Accents fold on Latin and Greek letters; vowel signs stay with their letter, so Hindi and Thai words are whole.

## Privacy rules
- **Name walk (pen test #3)**: members can find each other by name, but a name matches only on whole words (every
  query word is a word of the name: "ada", "lovelace", "ada lovelace"; never "lov") unless the viewer may see at
  least one research field of that profile (bio, fields, methods, topics, open questions, goals: `people.discoverable`). Typo
  matching never applies to the name of a profile the viewer may not discover.
- **People**: active humans whose account name or visible profile matches (`profile.api.visible_profile` for the viewer:
  a field the owner hid never produces a hit, it is only a read-only prefilter), plus `matching.api.search_people`
  meaning-based hits (the snippet still comes from the visible profile, never from the matcher's `why`). Blocks hide
  both ways (`moderation.api.blocked_ids`). An email-shaped query is an exact address lookup, only for members whose
  `account.api.privacy_prefs(...)["discoverable_by_email"]` is true (missing = false); it is never text-matched.
  Teen protection: `moderation.api.can_discover` / `can_contact` / `can_request` when present (first found wins,
  `(bool, reason)` tuples accepted); otherwise an adult only finds a 13 to 17 member when they share a group.
- **Groups**: groups the viewer is in, plus groups listed publicly (`groups.api.is_listed`: `meta.visibility == "public"`, or a
  legacy `discoverable`/`listed` flag without an explicit visibility; open; not an interview room or post discussion; creator not in a
  block with the viewer). Never a private group for a non-member. Each hit has `state` (the viewer's membership state); banned
  viewers get no hit; a non-member's `url` is `/join/{id}` (preview + ask to join), a member's `/chats/{id}`.
- **Posts**: the social bridge's `search_statuses` (as the viewer when their feed token is known) merged with Agora's
  own feed index (`feed_posts`, every word of the query in any order, at most 8 words), de-duplicated; only statuses with an explicit `public` visibility or the viewer's own (fail
  closed); blocked or inactive authors dropped; a 13 to 17 author's posts are dropped for viewers the teen rule
  (`moderation.api.teen_pair_allowed`) does not allow, so posts are not a side door to people search's teen protection.
- Groups, posts, papers and messages read blocks strictly: if blocks cannot be read the type is listed in `unavailable`.
- **Papers**: works imported by members (`integrations_works`), by title and abstract, de-duplicated by DOI/title.
  Other members' works count only when they come from a public source (`integrations.api.works_visible_to`): a private
  library, typed DOIs or an unknown source are found by their owner alone. Owners must be active, not in a block with the
  viewer, and (other than the viewer) not have turned "appear in search" off. Results never say which member holds a
  paper (`mine` only tells the viewer about themselves).
- **Messages**: the chat bridge's `search_messages(viewer's chat user id, q, limit)` only; never anyone else's. Without that
  method (or a chat account) the type is listed in `unavailable`. The real chat client needs the member's own key and returns nothing otherwise.
- Logs: counts and type only, never the query or the searcher.

Cross-module reads that have no `api.py` function yet (read-only, lazy, tolerant of the module missing): `profile.models.Profile`
(candidate prefilter), `feed.models.FeedPost`, `integrations.models.IntegrationWork`. Better as `search_*` functions in those
modules' `api.py`; swap when they exist.

## api.py
`search(db, viewer_id, q, kind="all", limit=20) -> dict` (same rules as the route, no rate limit; the result cap and
the name rule apply).

## Events
Publishes nothing, consumes nothing.

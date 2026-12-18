# reputation: ranks, Radiants, awards (and Finn)

Spec: `docs/spec/reputation.md`. **the founder 2026-12-10: Radiants work the same way Reddit karma does** (karma.py), on
top of the confirmed-help ledger. Launch core since 2026-12-10.

## Reddit-style Radiants (karma.py, numbers in `data/rules.json` "karma", proposal)
- Forum questions and Home posts are **posts**; forum answers/replies and Home replies are **comments**. A Home like
  is an upvote (Home has no downvote). Post Radiants = sum over the member's posts of `item_radiants(net votes)`,
  likewise comments. One for one up to 50 net votes per item, then `50 + 25*log2(net/50)` (diminishing returns, like
  Reddit); one item's downvotes cost at most 15; each total stops at -100.
- Awards add Radiants: **awardee** (receiver, per award rule) and **awarder** (1 for giving a peer award).
- Total Radiants = post + comment + awardee + awarder + confirmed help. Radiants go down with downvotes; the **badge
  never drops** (rank shows the highest step reached; `bombadil_requires_nod` still applies). Moderator undo
  (credit reversal, award revoke, content removal) may lower the badge to what is really earned.
- Anti-abuse: no self votes; AI agents never vote or earn; voters younger than 24 h, blocked pairs, inactive voters,
  and more than 10 counted votes from one member to one author in 30 days are stored but not counted (a flip never
  turns an uncounted vote into a counted one); anonymous items earn nothing; groups with recognition off earn nothing.
- Visibility (the founder 2026-12-10): **default `public` = every signed-in member** sees the badge and post/comment/total
  Radiants; members can choose connections or just me. The ledger and who voted are never shown.
- Events consumed: `questions.vote_changed` {target_kind question|post, target_id, author_id (null when anonymous),
  voter_id, value, ...}, `questions.status_changed` {target_kind, target_id, status visible|removed},
  `feed.like_changed` {status_id, voter_id, on, author_id?, is_reply?} (published by feed on like/unlike).
- Routes added: `GET /flair?ids=a,b` (<=100, visibility-filtered badges for lists); `/me` and `/user/{id}` carry
  `radiants` (`/me`: post, comment, awardee, awarder, help, total; others: post, comment, total).
- api.py adds `flair_for(db, user_ids, viewer_id)` and `breakdown(db, user_id)`.

The confirmed-help rules below still apply and add to the total.

## Locked vs proposed
- **Locked (the founder, 2026-12-06), code constants in `rules.py`:** tiers Scholar, Encyclopedist, Psychohistorian,
  First Speaker, Bombadil; levels Rama, Delta-V, Baxter, Axiom, Parallax (25 steps, rank = `<tier> · <level>`);
  points "Radiants"; 1 Parsec = 1,000 Radiants; headline awards The Prime Radiant, The Vault, Seldon Crisis,
  The Whisper-Ship; mascot Finn.
- **PROPOSALS, not yet confirmed by the founder, all data in `data/rules.json`:** the 25 thresholds
  (`round5(15*(n-1)^2.3)`), which events earn how many Radiants, the anti-gaming caps (50 per pair per 30 days,
  150 per person per day), award Radiants and who may give each award (Prime Radiant 1 per group per 30 days), peer
  awards (3 per week), what rank unlocks (last 12 months), and `bombadil_requires_nod` (open question, default off).
  Edit the JSON (or point `AGORA_REPUTATION_RULES_FILE` at another file) and restart; no migration needed.
  Chronons and Vectors are also proposals (computed, shown only on the member's own page).

## Rules (code)
- **Humans only.** Agents never earn, give or hold Radiants or awards: credits to agents are dropped, help
  "confirmed" by an agent (or by the earner's own agent, `User.owner_user_id`) earns nothing, `/me` returns 403 for
  agents, `/user/{agent}` 404, awards need `require_member_human` (13+ human).
- **Nothing for sale.** No handler for any payments/escrow/purchase event; no payment code imports this module (tested).
- **No streaks.** Radiants are lifetime; rank never decays. Chronons count months, never reset.
- Blocked pairs earn nothing from each other; banned members are frozen (no new credits); groups can turn
  recognition off (`reputation_group_settings`, admin only) and then nothing is credited or awarded in that group.
- Ledger `reputation_credits` is **append-only**: an undo appends a negative row with `reverses_id`. Idempotency key
  `source_key = "<event>:<source id>"`, one live (unreversed) credit per user and key, so a re-delivered event credits
  once. `requested` keeps the amount before caps (cap excess is dropped, not queued).
- Rank-up publishes `reputation.rank_changed` and notifies once per new highest step (Finn waves).
- Privacy: `rank_visibility` public | connections | private, **default public (all signed-in members)** since
  the founder's 2026-12-10 decision, **except younger members (13-17), whose default is `connections`** (audit P2-11), and
  whatever level they pick, a viewer the teen rule (`teen_pair_allowed`) keeps apart gets `visible: false`. Others see tier,
  level, step and parsecs only (never the exact Radiants, the ledger or who gave what) and visible headline awards
  without giver ids. "Under review" (moderator flag) hides the rank. No leaderboard exists.

## Earn rules (data/rules.json, proposal)
| Event | Earner | From (pair cap) | Radiants |
|---|---|---|---:|
| `assists.accepted` | receiver_id (the helper thanked) | giver_id | 10 x weight |
| `interview.rated` good_fit=true (false later reverses) | other_id | rater_id | 5 |
| `request.accepted` | both | the other | 2 |
| `missingpiece.resolved` | helper_id | author_id | 10 |
| `referee.answered` | `referee_id` (never present: the referee is an AI) | | 5 |
| `publishing.review_submitted` | `reviewer_id` (not in payload yet) | | 8 |
| `outsidetesters.finding_accepted` | tester_id | | 10 |
| `ledger.contribution_confirmed` (not published yet; `ledger.contribution_disputed` reverses) | user_id | by | 8 |
| awards | receiver | giver | peer 5, Whisper-Ship/Vault 25, Seldon Crisis 50, Prime Radiant 100 |

## Awards
- `peer`: any member human (13+), 3 per rolling 7 days, capped like other credits.
- `prime_radiant`: moderator or group admin, needs `group_id`, 1 per group per 30 days. (Community vote: not built.)
- `vault`: moderators only (e.g. an Idea Vault entry that later got built; staff judge that by hand).
- `seldon_crisis`: moderator or group admin.
- `whisper_ship`: moderator or group admin; `target_id` must be help of the receiver that was accepted (a live
  `assists.accepted` or `missingpiece.resolved` credit with that source id).
- Receiver can hide any award; moderators can revoke one (its Radiants are reversed).
- **Contact rule (audit P2-1, review M2).** An award notifies the receiver and may carry a note, so it is contact.
  `awards.contact_state` applies `moderation.api.may_reach` (no block either way + the rule for younger members):
  failing it is a 404 "receiver not found" (their profile is already hidden from the giver). When the receiver muted
  or restricted the giver, or (unless the two are connected) their contact preferences (`can_request`) do not answer
  "ok", the award answers 200 with the normal shape but is stored with `delivered = false`: no notification, no
  event, no Radiants for the receiver, never on their `/me`, profile or export. The giver's allowance and awarder
  Radiants move as usual (so a refusal is never visible and the weekly limit still stops spam). A
  moderator's headline award is staff contact: only blocks apply. Notes go through `moderation.api.check_text`.

## Routes (/v1/reputation)
GET `/ladder` (names, thresholds, earn rules, caps, unlocks); GET `/me` (rank, recent ledger, awards, chronons,
vectors, unlocks, peer_awards_left, settings); GET `/me/export` (needs a sign-in within the recent-auth window, else
401 `{"detail": {"code": "reauth_required", ...}}`, audit P2-12); GET/PUT `/settings` {rank_visibility};
GET `/user/{id}` (visibility-filtered); POST `/awards`; POST `/awards/{id}/visibility` {visible};
POST `/awards/{id}/revoke` (moderator); GET/POST `/groups/{id}/recognition` (member / admin);
moderator: GET `/admin/users/{id}/credits`, POST `/admin/credits/{id}/reverse`, POST `/admin/users/{id}/review`
{value}, POST `/admin/users/{id}/bombadil-nod` {value}.

## api.py
`radiants(db, user_id) -> int`, `rank(db, user_id) -> dict` (not filtered), `visible_rank(db, user_id, viewer_id)`,
`recent_radiants(db, user_id, days=365) -> int`, `unlocks(db, user_id) -> list[str]`, `export_user_data`, `delete_user_data`.

## Events
Consumes every event named in `data/rules.json` (`earn` and `reverse`) and `user.deleted` (removes the member's
ledger rows, settings and awards received; reverses and deletes awards they gave; blanks them as `from_user_id`).
Publishes `reputation.rank_changed` {user_id, step, tier, level}, `reputation.award_given` {award_id, kind,
receiver_id, group_id}; notifications `reputation.rank_up`, `reputation.award`.

## Gaps (need other modules)
- `ledger` should publish `ledger.contribution_confirmed` {contribution_id, group_id, user_id (contributor), by}
  when another member confirms an entry.
- `publishing.review_submitted` should carry `reviewer_id` (the reviewer's own rank only; never shown to others).
- Unlocks are exposed (`api.unlocks`) but not yet enforced by requests/tickles/groups/moderation.
- "Under review" is a manual moderator flag; moderation has no account-takeover event to set it automatically.
- Finn artwork is not in the repo yet; the web page uses a text placeholder.

## Switched-off modules
Award `target_kind`s belong to modules (`awards.TARGET_KIND_MODULE`: `assist` assists, `missingpiece` missingpiece,
`vault_entry` vault, `post` feed, `answer` questions, `message` chat, `group` groups, `other` none). A kind whose module
is off is refused with the same 400 as an unknown kind (`awards.target_kinds()`), and comes back when the module is on.
Votes from a source whose module is off (`karma.SOURCE_MODULE`) count for nothing.

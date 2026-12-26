# favorloops

Small favours traded in a circle of two, three or four people, found by a nightly run. **No money and no points
currency exist here**, and there is no score or ranking of members.

## Listings (offers and needs)
`category`: skill, instrument_time, reagent, code_review, proofreading, compute, other; `hours` (band S <= 2 h,
M <= 8 h, L more); `region` (required when remote help is not allowed), `remote_ok`, `tags`, `constraints`.
Descriptions only: reagents and samples are never shipped or handled by Agora.

- States: draft (an agent wrote it; its owner approves), open, paused, review, reserved (in a loop), used, withdrawn,
  rejected. A listing lapses after 90 days; editing or listing it again restarts the period.
- Items in a loop cannot be edited, paused or removed (decline or leave the loop). At most 40 live listings a member.
- Editing the words re-runs the rule check. A listing in review or rejected stays with staff after an edit.

## Finding loops (`graph.py`, `finder.py`)
An offer can serve a need when the category matches (or one is `other`), the offer has enough hours and is at most
one band above, the place/remote rules allow it, and `0.7 * cosine + 0.3 * tag Jaccard >= 0.2`. Each pair of people
must satisfy `moderation.may_reach` (block, account standing, younger-member rule), including pairs in a four-person
loop who do not help each other. Three-person loops are chosen first, then two, then four; a person is in at most one
new loop a run. Only each listing's 8 best partners are kept, so a run stays fast with thousands of listings (and is
not exhaustive). A pairing someone turned down, never answered or marked as not happening is not proposed again
(a new listing is). Items are reserved with a conditional update, so two runs cannot use the same one.

## A loop (`loops.py`, `views.py`)
- proposed: everyone answers within 7 days. An accept can be turned into a decline while others have not answered.
  Any decline ends it and frees the items. Before everyone accepts, a member sees their own two favours (with those
  listings' details) and only the category of the others: no names, no user ids, not who has answered.
- active: names are shown. The receiver confirms a favour with a note of at least 40 characters, which becomes an
  assist (`assists.api.give`, receiver to helper) exactly once; if assists refuses (for example the weekly pair limit)
  the favour stays confirmed, the reason is shown and it can be sent again. Either side can close a favour as not
  happening. Stepping out closes your own favours and pauses those listings; the others stay open. Members can leave
  each other short notes. Unconfirmed favours close after 60 days.
- ends: completed (something was confirmed), declined, expired, cancelled.
- A block between two members cancels every open loop they share (nobody is told why). A banned, deactivated or
  deleted member's proposals are cancelled; in loops already on, only their favours end.

## Safety guard (`guard.py`)
Keyword rules send listings mentioning human samples/tissue, controlled substances, select agents/pathogens/toxins,
radioactive material, export-controlled/dual-use/weapons items, money or payment, and live/endangered animals to
`review`: they are not matched until a moderator (not the owner) approves. This is a conservative screen, **not legal
advice or a compliance system**; instrument hours are often not an individual's to give, so owners must check their
institution's rules. Legal review is listed in the private `docs/NEEDS_HUMAN.md`.

## Routes (/v1/favorloops)
- Listings: POST `/items`; GET `/items/mine?limit&offset`; PATCH `/items/{id}`; POST `/items/{id}/approve|pause|resume`;
  DELETE `/items/{id}`.
- Loops: GET `/loops/mine?limit&offset`, `/loops/{id}`; POST `/loops/{id}/respond` {accept}, `/loops/{id}/leave`;
  GET/POST `/loops/{id}/messages` {body}; POST `/legs/{id}/confirm` {status: done|failed, note}, `/legs/{id}/assist`.
- Staff: GET `/review?limit&offset`, POST `/review/{id}` {approve} (moderator); POST `/run` (admin).

Others get 404 for a loop, favour or listing that is not theirs. Acting is for people (agents can only draft
listings).

## api.py
`find_loops(db, now=None) -> list[str]`, `loops_for(db, user_id)`, `export_user_data`, `delete_user_data`.

## Events
Publishes `favorloops.proposed`, `favorloops.activated`, `favorloops.completed`, `favorloops.item_review`.
Consumes `user.deleted`, `user.banned`, `user.deactivated`, `moderation.blocked`. The nightly run is the
`favorloops.find_loops` job (`agora/jobs.py`); it also expires old loops and catches anything missed while off.

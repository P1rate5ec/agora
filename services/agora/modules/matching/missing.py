"""The Missing Volume shelf: people who have what the viewer is looking for, or who are looking for what the viewer
has. OFF unless `AGORA_MATCHING_MISSING_VOLUME=on` (network mode only).

The two shelves of the network ranker find people who are close (same words, shared co-authors). A good
collaborator is often not close: the experimentalist who needs a statistician. This shelf pairs an offer with a
need, whatever the fields and however different the writing.

- Offers: a member's methods and, with `AGORA_MATCHING_QUESTIONS=on`, their `offers` answers (answers.py).
- Needs: the words of a member's open questions and, with that switch, their `wants` answers.
- A need matches an offer only when EVERY word of the offer is among the need words ("statistical model" does
  not match "mouse model"), and the person looking does not already list that offer themselves.

Order: people where it works both ways, or who have something the viewer said matters a lot, come first; then by the
number of matched offers (a wish that matters a lot counts 2, one that matters little 0.5), then by text similarity.
Places: one place in five (the 3rd, 8th, 13th, ...) when the shelf has anyone; the other places keep the
network ranker's order. Nobody enters who fails a hard rule, and only people already in the ranker's candidate
pool are looked at (nearest by text plus network links; a needs index would widen that: not built).

Privacy: the shelf reads only what the member lets matching use (fingerprints never hold private answers; an
answer at level `off` is not read, one at level `matching` is read here and never named anywhere). The
card names an offer only when the viewer may see that method on the person's profile, and names a need of theirs
only when the viewer may see their open questions; otherwise the card says nothing about it. The shelf label is
shown only to a viewer who may see something of the person (as for the other shelves). A place on this shelf does
tell the viewer that some need and offer fit, as the classic ranking's "complement" score already does.

Not measured: the offline test set (publication records) has no open questions, needs or offers, so this shelf
is empty there and cannot change a list (a test checks that lists are identical when nobody has a need). It needs
members' answers and a rating test with design partners. A viewer without known author identity gets the classic
ranking (network.py), so this shelf does not reach them yet.
"""
from __future__ import annotations

import os
from collections.abc import Callable

from agora.core.embeddings import tokenize

from .answers import IMPORTANCE_WEIGHT, NOTHING, Given
from .models import Fingerprint

MV_ENV = "AGORA_MATCHING_MISSING_VOLUME"
FIRST, EVERY = 2, 5  # 0-based places 2, 7, 12, ...
SHELF = "missing_volume"


def enabled() -> bool:
    return os.environ.get(MV_ENV, "off").strip().lower() in {"on", "1", "true", "yes"}


def offers_of(fp: Fingerprint, ans: Given = NOTHING) -> list[str]:
    return list(dict.fromkeys([*(fp.methods or []), *ans.offers]))


def needs_of(fp: Fingerprint, ans: Given = NOTHING) -> set[str]:
    words = set(fp.needs or [])
    for item in ans.wants:
        words |= set(tokenize(item))
    return words


def gives(seeker: Fingerprint, other: Fingerprint, a_seeker: Given = NOTHING, a_other: Given = NOTHING) -> list[str]:
    """The other person's offers that the seeker is looking for (whole offer in the seeker's need words)."""
    needs, own = needs_of(seeker, a_seeker), {o.lower() for o in offers_of(seeker, a_seeker)}
    out = []
    for offer in offers_of(other, a_other):
        words = set(tokenize(offer))
        if words and words <= needs and offer.lower() not in own:
            out.append(offer)
    return out


def importance_of(offer: str, seeker: Given) -> str:
    """How much the wish behind a matched offer matters to the seeker: the strongest wish that holds the whole offer;
    `normal` when it came from an open question or no importance was given."""
    words = set(tokenize(offer))
    found = [seeker.importance.get(w.lower(), "normal") for w in seeker.wants if words <= set(tokenize(w))]
    return max(found, key=IMPORTANCE_WEIGHT.__getitem__) if found else "normal"


def shelf(viewer: Fingerprint, pool: dict[str, Fingerprint], tie: dict[str, float],
          ans: dict[str, Given] | None = None) -> list[str]:
    """People in `pool` with a need and offer fit in either direction, best first. `ans`: answers.given(...)."""
    ans = ans or {}
    mine = ans.get(viewer.user_id, NOTHING)
    rows = []
    for uid, other in pool.items():
        theirs = ans.get(uid, NOTHING)
        to_me = [importance_of(o, mine) for o in gives(viewer, other, mine, theirs)]
        from_me = [importance_of(o, theirs) for o in gives(other, viewer, theirs, mine)]
        if to_me or from_me:
            first = bool(to_me and from_me) or "high" in to_me
            rows.append((-int(first), -sum(IMPORTANCE_WEIGHT[i] for i in to_me + from_me), -tie.get(uid, 0.0), uid))
    return [uid for *_, uid in sorted(rows)]


def place(picks: list[tuple[str, str]], candidates: list[str], limit: int,
          allowed: Callable[[str], bool]) -> list[tuple[str, str]]:
    """Give places FIRST, FIRST+EVERY, ... of `picks` to shelf people who are not in the list yet (the others move
    down; the list is cut to `limit`). A shelf person already in the list keeps their place and gets the label."""
    wanted = set(candidates)
    out = [(uid, SHELF if uid in wanted else label) for uid, label in picks]
    taken = {uid for uid, _ in out}
    queue = [uid for uid in candidates if uid not in taken]
    at = FIRST
    while queue and at < limit:
        uid = queue.pop(0)
        if not allowed(uid):
            continue
        out.insert(min(at, len(out)), (uid, SHELF))
        at += EVERY
    return out[:limit]

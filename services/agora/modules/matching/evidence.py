"""Evidence on match cards (both rankers). On by default; `AGORA_MATCHING_EVIDENCE=off` turns it off.

The card's `why` is one sentence. Each card also carries `evidence`: up to `MAX_ITEMS` short,
separate reasons a member can check, each with a `kind` the apps can show as its own chip:
`coauthors`, `methods`, `topics`, `offers` (they have what you asked about), `wants` (they asked about what you
have), `fields` (the same field, or a different one), `distance` (how far
from their field they want to look).

Privacy (fail closed, the same rules as `ranking.why_line`): a method, topic or field of the other person is named
only when it is on their profile as this viewer may see it; the shared co-author count only when the viewer may
see something of them (and never when the network ranker did not count it); what they asked about only when the
viewer may see their open questions. An answer to the matching questions (answers.py) is named only when its owner
chose the level `shown`. Nothing here is new data: it is the stored overlap, split into parts.
"""
from __future__ import annotations

from . import missing, ranking, switches
from .answers import NOTHING, Given
from .models import Fingerprint

EVIDENCE_ENV = "AGORA_MATCHING_EVIDENCE"
MAX_ITEMS = 4
DISTANCE_TEXT = {1: "They are looking within their own field", 2: "They are looking close to their own field",
                 4: "They are open to people outside their field", 5: "They want to meet people far from their field"}


def enabled() -> bool:
    return switches.on(EVIDENCE_ENV, default=True)


def items(viewer: Fingerprint, other: Fingerprint, feats: dict, visible: dict | None,
          mine: Given = NOTHING, theirs: Given = NOTHING) -> list[dict]:
    """`mine` / `theirs`: the two members' answers to the matching questions (answers.given), if switched on."""
    t = ranking.visible_terms(visible)
    shown = ranking.shown_features(feats, visible)
    out: list[dict] = []
    n = int(feats.get("_n_coauthors") or 0)
    if n and any(t.values()):
        out.append({"kind": "coauthors", "text": f"You share {n} co-author{'s' if n > 1 else ''}"})
    if shown["methods"]:
        out.append({"kind": "methods", "text": f"You both use {ranking._list(shown['methods'], 3)}"})
    # Their offer is named when it is a method this viewer may see, or an answer they chose to show.
    may_name = {m.lower() for m in t["methods"]} | ({o.lower() for o in theirs.offers} if theirs.show_offers else set())
    offers = [m for m in missing.gives(viewer, other, mine, theirs) if m.lower() in may_name]
    if offers:
        out.append({"kind": "offers", "text": f"They work with {ranking._list(offers)}, which you asked about"})
    # Their need is named only when the viewer could read it anyway: their open questions on the profile this
    # viewer may see, or a `wants` answer they chose to show.
    wants: list[str] = []
    if (visible or {}).get("open_questions"):
        wants = missing.gives(other, viewer, NOTHING, mine)
    much: set[str] = set()
    if theirs.show_wants:
        asked = Given(wants=theirs.wants)
        wants += [w for w in missing.gives(_only_answers(other), viewer, asked, mine) if w not in wants]
        if theirs.show_importance:  # said only of a wish that is itself shown
            much = {w for w in wants if missing.importance_of(w, theirs) == "high"}
    if wants:
        out.append({"kind": "wants", "text": f"They asked about {ranking._list(wants)}, which you work with"
                    + (" (it matters a lot to them)" if much & set(wants[:2]) else "")})
    if shown["topics"]:
        out.append({"kind": "topics", "text": f"You both work on {ranking._list(shown['topics'], 3)}"})
    fields = [f for f in (other.fields or []) if f in t["fields"]]
    both = [f for f in (viewer.fields or []) if f in fields]
    if both:
        out.append({"kind": "fields", "text": f"You both work in {ranking._list(both)}"})
    if feats.get("cross", 0.0) >= 0.99 and viewer.fields and fields:
        out.append({"kind": "fields", "text": f"A different field: {fields[0]}"})
    if theirs.show_distance and theirs.distance in DISTANCE_TEXT:
        out.append({"kind": "distance", "text": DISTANCE_TEXT[theirs.distance]})
    return out[:MAX_ITEMS]


def _only_answers(fp: Fingerprint) -> Fingerprint:
    """The same person with no open-question words, so only their shown `wants` answers count as needs. Their own
    methods stay, so nothing they already list is offered back to them."""
    return Fingerprint(user_id=fp.user_id, methods=list(fp.methods or []), needs=[])

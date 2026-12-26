"""The "people you already publish with" row: `GET /v1/matching/colleagues` (network mode only; empty otherwise).

The network ranker keeps earlier co-authors out of both shelves (they are not new contacts; network.py). They are
still worth one tap: a member who joins usually wants the people they already work with. This list shows them on
their own, apart from the suggestions.

Who is listed: members the viewer has published with, recognised from KNOWN author keys only (sign-in ORCID iD,
connected accounts; never the guessing heuristic), in either direction: their key is in the viewer's verified
record, or the viewer's key is in theirs. The same rules as a suggestion apply (not connected or pending, not
blocked either way, not skipped or saved, active human, younger-member rule), except goals and languages: these
people already work together.

Privacy: the same test as the `known_colleague` label on a suggestion card. A viewer without a known author
identity gets an empty list, and a person the viewer may see nothing of is never listed. The viewer learns only
that an account belongs to someone in their own publication record.
A member who signs in with ORCID but uses an account name their co-authors would not recognise can opt out of this
list (recognition.py): they are then in nobody's row, and their own row is empty.
"""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core.models import User

from . import answers, coauthor_index, deps, evidence, network, overlap, ranking, recognition, service
from .fingerprint import _key, get_fingerprint
from .models import Fingerprint

MAX_LOOKED_AT = 200


def _by_sign_in(db: Session, wrote_with: set[str], viewer_id: str) -> set[str]:
    """Members whose sign-in ORCID iD is in the viewer's own co-author record."""
    out: set[str] = set()
    keys = sorted(wrote_with)
    for i in range(0, len(keys), coauthor_index.CHUNK):
        part = keys[i:i + coauthor_index.CHUNK]
        rows = db.execute(select(User.id, User.orcid).where(func.lower(User.orcid).in_(part), User.id != viewer_id))
        out |= {uid for uid, orcid in rows if orcid and _key(orcid) in wrote_with}
    return out


def cards(db: Session, user_id: str, limit: int = 10) -> list[dict]:
    if not network.enabled():
        return []
    viewer = get_fingerprint(db, user_id)
    if viewer is None:
        return []
    hidden = recognition.opted_out_ids(db)
    if user_id in hidden:
        return []  # it works both ways (recognition.py)
    me = service._active_humans(db, [user_id]).get(user_id)
    own = network.viewer_identity(db, user_id, me.orcid if me is not None else None)
    if not own:
        return []  # fail safe: without a known identity nobody can be recognised as a colleague
    excluded = service.excluded_ids(db, user_id)
    find = coauthor_index.candidates if coauthor_index.enabled() else network.network_candidates
    aa, _, found = find(db, viewer, excluded, own)
    wrote_with = {_key(k) for k in viewer.coauthors or []}
    found |= _by_sign_in(db, wrote_with, user_id) - excluded
    found -= hidden
    order = sorted(found, key=lambda u: (-aa.get(u, 0.0), u))[:MAX_LOOKED_AT]
    users = service._active_humans(db, order)
    fps = {fp.user_id: fp for fp in db.execute(select(Fingerprint).where(Fingerprint.user_id.in_(order))).scalars()}
    w = ranking.get_weights(db)
    seen_as = deps.visible_profiles(db, set(users), user_id) if users else {}
    rules = service.PairRules(db, user_id, set(users))
    common = overlap.shared(db, viewer, list(fps.values())) if fps else {}
    given = answers.given(db, [user_id, *users]) if evidence.enabled() else None
    out: list[dict] = []
    for uid in order:
        if len(out) >= limit:
            break
        other, user = fps.get(uid), users.get(uid)
        if other is None or user is None or not ranking.is_shown(seen_as.get(uid)):
            continue
        if not rules.ok(uid):
            continue
        feats = ranking.features(viewer, other)
        feats["_complement"] = network.complement_items(viewer, other)
        card = service.card(db, viewer, other, user, feats, ranking.score(feats, w), seen_as.get(uid), common.get(uid, {}),
                            given)
        card["shelf"] = "known_colleague"
        out.append(card)
    return out

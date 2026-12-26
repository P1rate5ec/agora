"""Suggestions, save/skip, outcomes, people search."""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.embeddings import embed_one, tokenize
from agora.core.errors import BadRequest, NotFound
from agora.core.ids import utcnow
from agora.core.models import User

from . import answers, crossfield, deps, evidence, network, overlap, ranking, recognition, textsim
from .fingerprint import current, get_fingerprint
from .models import Fingerprint, Outcome, Saved

POOL_FACTOR = 5
MAX_POOL = 500  # hard cap on candidates looked at per suggestions call (retrieval widens in batches up to this)


def _active_humans(db: Session, ids: list[str]) -> dict[str, User]:
    if not ids:
        return {}
    rows = db.execute(
        select(User).where(User.id.in_(ids), User.status == "active", User.is_agent.is_(False))
    ).scalars()
    users = {u.id: u for u in rows}
    live = deps.reachable_ids(db, set(users))  # the one rule: age-held and never-checked accounts are not shown
    return {k: u for k, u in users.items() if k in live}


SKIP_DAYS_ENV = "AGORA_MATCHING_SKIP_DAYS"


def skip_days() -> int:
    """How long a skip keeps someone out of the member's suggestions (default 90 days; 1-3650)."""
    try:
        return min(max(int(os.environ.get(SKIP_DAYS_ENV, "90")), 1), 3650)
    except ValueError:
        return 90


def skipped_ids(db: Session, user_id: str) -> set[str]:
    """People the member skipped within `skip_days()` (kept out of suggestions and the Collision card)."""
    since = utcnow() - timedelta(days=skip_days())
    return set(db.execute(
        select(Outcome.other_id).where(Outcome.user_id == user_id, Outcome.kind == "skip", Outcome.created_at >= since)
    ).scalars())


def _skipped_and_saved(db: Session, user_id: str) -> set[str]:
    saved = db.execute(select(Saved.other_id).where(Saved.user_id == user_id)).scalars()
    return skipped_ids(db, user_id) | set(saved)


def excluded_ids(db: Session, user_id: str) -> set[str]:
    return (
        {user_id}
        | deps.blocked_ids(db, user_id)
        | deps.connected_or_pending(db, user_id)
        | _skipped_and_saved(db, user_id)
        | _collision_partner(db, user_id)
    )


def _collision_partner(db: Session, user_id: str) -> set[str]:
    """This week's Collision of the Week partner (shown in the member's card, so not repeated as a suggestion). Only
    the Collision the card shows now counts: an older partner may be suggested again (review 2 finding 5)."""
    from .collision import current_partner  # lazy: collision imports this module

    other = current_partner(db, user_id)
    return set() if other is None else {other}


_UNSET: dict = {}


def card(db: Session, viewer: Fingerprint, other: Fingerprint, user: User, feats: dict, s: float,
         visible: dict | None = _UNSET, common: dict | None = None, given: dict | None = None) -> dict:
    """`visible`: the other's profile as the viewer sees it, when the caller loaded it in a batch.
    `common`: overlap.shared for this pair, `given`: answers.given for both, likewise."""
    if visible is _UNSET:
        visible = deps.visible_profile(db, other.user_id, viewer.user_id)
    if common is None:
        common = overlap.shared(db, viewer, [other]).get(other.user_id)
    named = overlap.added_to(visible, common)  # what the reasons may name: also what both list (overlap.py)
    shown = ranking.shown_features(feats, named)  # audit N4: never name what the viewer may not see
    fields = list((visible or {}).get("fields") or [])
    out = {
        "user_id": other.user_id,
        "display_name": shown_name(visible),
        "score": ranking.display_score(feats["sim"]),  # text similarity only, bucketed (audit P2-5)
        "why": ranking.why_line(viewer, other, feats, named),
        "headline": headline(visible),
        "fields": fields,
        "cross_field": feats["cross"] >= 0.5 and bool(fields),
        "shared_methods": shown["methods"],
        "shared_topics": shown["topics"],
    }
    if evidence.enabled():  # separate, checkable reasons (evidence.py)
        ans = answers.given(db, [viewer.user_id, other.user_id]) if given is None else given
        out["evidence"] = evidence.items(viewer, other, feats, named, ans.get(viewer.user_id, answers.NOTHING),
                                         ans.get(other.user_id, answers.NOTHING))
    return out


def shown_name(visible: dict | None) -> str:
    """The name as the viewer may see it (audit B9): the profile's visible `display_name`, never `User.display_name`
    directly; unknown or hidden -> "Member". profile.visible_profile decides the fallback for a hidden name."""
    name = str((visible or {}).get("display_name") or "").strip()
    return name or "Member"


def headline(visible: dict | None) -> str:
    """One line under the name: career stage and fields, only what the viewer may see (review #19)."""
    if not visible:
        return ""
    from agora.modules.profile.api import stage_label  # a visible profile exists, so the module does

    fields = ", ".join((visible.get("fields") or [])[:2])
    return " · ".join(x for x in (stage_label(visible.get("career_stage")), fields) if x)


def suggestions(db: Session, user_id: str, limit: int = 10) -> list[dict]:
    if network.enabled():  # the default; see network.py
        return network.suggestions(db, user_id, limit)
    return classic_suggestions(db, user_id, limit)


@dataclass(frozen=True)
class Ranked:
    """The order Discover shows, without the cards. `pool`: how many people the rules let the ranker order for this
    member; `related`: those with anything in common with the viewer (text above the model's floor, or co-authors)."""

    order: list[str]
    pool: int
    related: set[str]


def ranked(db: Session, user_id: str, limit: int = 10) -> Ranked:
    """The people `suggestions(db, user_id, limit)` shows, in the same order: the same retrieval, rules and ranker (one
    code path). Builds no cards and counts nothing (no exposure): for callers that are not showing a list."""
    if network.enabled():
        got = network.shelves(db, user_id, limit, count=False)
        if got is not None:
            order = [uid for uid, shelf in got.picks if shelf != "known_colleague"]  # fill-ins, not fits
            return Ranked(order, got.pool, {uid for uid, shelf in got.picks
                                            if shelf == "periphery_contact" or _above_floor(got.ranked[uid][2])})
    _viewer, scored = _classic(db, user_id, limit)
    return Ranked([o.user_id for _s, o, _u, _f in scored[:limit]], len(scored),
                  {o.user_id for _s, o, _u, f in scored if f["sim"] > 0.0 or f["coauthors"] > 0.0})


def _above_floor(sim: float) -> bool:
    return ranking.calibrate(sim, ranking.sim_floor()) > 0.0


def classic_suggestions(db: Session, user_id: str, limit: int = 10) -> list[dict]:
    """The classic ranking (also the network ranker's fail-safe fallback, network.py)."""
    # Hold the viewer's row for the whole call: the session's identity map keeps only weak references, so without it
    # every per-candidate age/teen check (deps.teen_pair_allowed, visible_profile) loaded the viewer again (~80 user
    # queries per call in the 2026-12-16 load test).
    me = db.get(User, user_id)
    viewer, scored = _classic(db, user_id, limit)
    if viewer is None:
        return []
    top = scored[:limit]
    seen_as = deps.visible_profiles(db, {o.user_id for _s, o, _u, _f in top}, user_id)  # one batch for the cards
    common = overlap.shared(db, viewer, [o for _s, o, _u, _f in top])
    given = answers.given(db, [user_id, *(o.user_id for _s, o, _u, _f in top)]) if evidence.enabled() else None
    cards = [card(db, viewer, o, u, f, s, seen_as.get(o.user_id), common.get(o.user_id, {}), given)
             for s, o, u, f in top]
    del me  # (kept alive until here on purpose, see above)
    return cards


def _other_field(row: tuple[float, Fingerprint, User, dict]) -> bool:
    return row[3]["cross"] >= crossfield.OTHER_FIELD and row[3]["sim"] > 0.0


def _classic(db: Session, user_id: str,
             limit: int) -> tuple[Fingerprint | None, list[tuple[float, Fingerprint, User, dict]]]:
    """The viewer's fingerprint and everyone the classic ranker scored for them, best first."""
    viewer = current(db, user_id)
    if viewer is None or not textsim.own_vector(viewer):
        return None, []  # cold start: nothing to match on until the profile or works exist
    me = db.get(User, user_id)  # held for the whole call (classic_suggestions says why)
    excluded = excluded_ids(db, user_id)
    distance = answers.distance_of(db, user_id)
    w = ranking.dialled(ranking.get_weights(db), distance)
    scored: list[tuple[float, Fingerprint, User, dict]] = []
    seen: set[str] = set()
    batch = limit * POOL_FACTOR + 10
    # Per-pair filters (blocked by the other side, pending requests, hard rules, age rules, inactive users) run after
    # retrieval, so filtered people could use up the pool and fewer than `limit` cards came back. Fetch the next
    # nearest batch (excluding everyone already looked at) until `limit` people pass or MAX_POOL were looked at.
    while len(scored) < limit and len(seen) < MAX_POOL:
        k = min(batch, MAX_POOL - len(seen))
        pool = textsim.nearest(db, textsim.own_vector(viewer), k=k, version=viewer.index_version,
                               where=[Fingerprint.user_id.not_in(excluded | seen)])
        seen |= {fp.user_id for fp, _ in pool}
        scored += _eligible(db, viewer, pool, w)
        if len(pool) < k:
            break  # nobody left to look at
    scored.sort(key=lambda t: (-t[0], t[1].user_id))
    if crossfield.wanted(distance):  # one place in five for someone from another field
        far = [t for t in scored if _other_field(t)]
        far.sort(key=lambda t: (-t[3]["sim"], t[1].user_id))
        head = crossfield.place(scored, far, limit, _other_field)
        placed = {t[1].user_id for t in head}
        scored = head + [t for t in scored if t[1].user_id not in placed]
    del me
    return viewer, scored


class PairRules:
    """The per-pair rules of a suggestion list, loaded once per request: blocks either way, open requests, the rule
    for younger members (per pair only for a younger/adult pair). Same answers as the per-pair deps calls."""

    def __init__(self, db: Session, user_id: str, candidates: set[str]) -> None:
        self.db, self.user_id = db, user_id
        self.blocked = deps.blocked_ids(db, user_id)
        self.pending = deps.pending_with(db, user_id)
        self.minors = deps.minor_ids(db, candidates | {user_id})
        # Blocks come from the batch (moderation.api.blocked_ids: either direction) unless is_blocked was replaced.
        self.per_pair = not deps.own(deps.is_blocked)

    def ok(self, other_id: str) -> bool:
        if other_id in self.blocked or deps.is_blocked(self.db, self.user_id, other_id) if self.per_pair \
                else other_id in self.blocked:
            return False
        if (other_id in self.pending) if self.pending is not None else deps.has_pending(self.db, self.user_id, other_id):
            return False
        if self.minors is not None and (other_id in self.minors) == (self.user_id in self.minors):
            return True  # same age class: the younger-member rule has nothing to say
        return bool(deps.teen_pair_allowed(self.db, self.user_id, other_id))


def _eligible(db: Session, viewer: Fingerprint, pool: list[tuple[Fingerprint, float]],
              w: dict[str, float]) -> list[tuple[float, Fingerprint, User, dict]]:
    """Score the candidates that pass every per-pair rule."""
    user_id = viewer.user_id
    users = _active_humans(db, [fp.user_id for fp, _ in pool])
    rules = PairRules(db, user_id, set(users))  # one batch for the pool, no query per candidate
    co = {o.user_id for o, _ in pool if o.user_id in users and (o.coauthors or [])}
    seen_as = deps.visible_profiles(db, co, user_id) if co else {}
    hidden = recognition.opted_out_ids(db) if co and viewer.coauthors else set()
    out = []
    for other, sim in pool:
        user = users.get(other.user_id)
        if user is None or not ranking.pair_allowed(viewer, other):
            continue
        if not rules.ok(other.user_id):  # blocks, open requests; adults and younger members meet through groups
            continue
        feats = ranking.features(viewer, other, sim)
        if feats["coauthors"] and (not ranking.is_shown(seen_as.get(other.user_id)) or hidden & {user_id, other.user_id}):
            # Audit P2-5: the place in the list must not reveal co-authors of someone the viewer may see nothing of,
            # nor of someone who opted out of being recognised by co-authors.
            feats = recognition.without_coauthors(feats)
        out.append((ranking.score(feats, w), other, user, feats))
    return out


def pair_features(db: Session, user_id: str, other_id: str) -> dict:
    a, b = get_fingerprint(db, user_id), get_fingerprint(db, other_id)
    if a is None or b is None:
        return {}
    feats = ranking.features(a, b)
    if feats["coauthors"] and recognition.opted_out(db, user_id, other_id):
        feats = recognition.without_coauthors(feats)
    return ranking.public_features(feats)


def record_outcome(db: Session, user_id: str, other_id: str, kind: str) -> Outcome:
    if kind not in ranking.LABELS and kind != "unsave":
        raise BadRequest(f"unknown outcome {kind}")
    row = Outcome(user_id=user_id, other_id=other_id, kind=kind, features=pair_features(db, user_id, other_id))
    db.add(row)
    db.flush()
    ranking.maybe_retrain(db)
    return row


def _check_target(db: Session, user_id: str, other_id: str) -> None:
    if other_id == user_id:
        raise BadRequest("cannot act on yourself")
    users = _active_humans(db, [other_id])
    if other_id not in users or deps.is_blocked(db, user_id, other_id):
        raise NotFound("user not found")


def save(db: Session, user_id: str, other_id: str) -> None:
    _check_target(db, user_id, other_id)
    exists = db.execute(
        select(Saved).where(Saved.user_id == user_id, Saved.other_id == other_id)
    ).scalar_one_or_none()
    if exists is None:
        db.add(Saved(user_id=user_id, other_id=other_id))
        record_outcome(db, user_id, other_id, "save")


def skip(db: Session, user_id: str, other_id: str) -> None:
    _check_target(db, user_id, other_id)
    for row in db.execute(select(Saved).where(Saved.user_id == user_id, Saved.other_id == other_id)).scalars():
        db.delete(row)
    record_outcome(db, user_id, other_id, "skip")


def unsave(db: Session, user_id: str, other_id: str) -> bool:
    """Remove from saved. Idempotent; no check on the other person (nothing about them is revealed or changed)."""
    rows = list(db.execute(select(Saved).where(Saved.user_id == user_id, Saved.other_id == other_id)).scalars())
    for row in rows:
        db.delete(row)
    if rows:
        record_outcome(db, user_id, other_id, "unsave")
    db.flush()
    return bool(rows)


def unskip(db: Session, user_id: str, other_id: str) -> bool:
    """Undo a skip: the skip outcomes for this pair are deleted (the learner forgets the mistake too), so the person
    can be suggested again. Idempotent. The skipped person is never told, either way."""
    rows = list(db.execute(select(Outcome).where(
        Outcome.user_id == user_id, Outcome.other_id == other_id, Outcome.kind == "skip")).scalars())
    for row in rows:
        db.delete(row)
    db.flush()
    return bool(rows)


def unskip_all(db: Session, user_id: str) -> int:
    """Undo every skip that still keeps someone out of the member's list (older ones stay as history). Returns how many
    people the member had skipped: their own count, not how many of them can still be suggested."""
    ids = skipped_ids(db, user_id)
    for other_id in ids:
        unskip(db, user_id, other_id)
    return len(ids)


def saved_list(db: Session, user_id: str) -> list[dict]:
    rows = db.execute(
        select(Saved).where(Saved.user_id == user_id).order_by(Saved.created_at.desc())
    ).scalars().all()
    blocked = deps.blocked_ids(db, user_id)
    users = _active_humans(db, [r.other_id for r in rows])
    viewer = get_fingerprint(db, user_id)
    theirs = db.execute(select(Fingerprint).where(Fingerprint.user_id.in_(list(users)))).scalars().all()
    common = overlap.shared(db, viewer, theirs) if viewer is not None else {}
    fps = {fp.user_id: fp for fp in theirs}
    seen_as = deps.visible_profiles(db, set(users), user_id) if users else {}
    hidden = recognition.opted_out_ids(db) if viewer is not None and viewer.coauthors else set()
    per_pair = not deps.own(deps.is_blocked)  # a stand-in for the rule is asked per person (PairRules)
    out = []
    for r in rows:
        u = users.get(r.other_id)
        if u is None or r.other_id in blocked or (per_pair and deps.is_blocked(db, user_id, r.other_id)):
            continue
        visible = seen_as.get(r.other_id)
        item = {"user_id": r.other_id, "display_name": shown_name(visible), "saved_at": r.created_at.isoformat(), "why": "",
                "headline": headline(visible), "fields": list((visible or {}).get("fields") or [])}
        other = fps.get(r.other_id)
        if viewer is not None and other is not None:
            feats = ranking.features(viewer, other, textsim.viewer_cosine(viewer, other))
            if feats["coauthors"] and hidden & {user_id, r.other_id}:
                feats = recognition.without_coauthors(feats)
            item["why"] = ranking.why_line(viewer, other, feats, overlap.added_to(visible, common.get(r.other_id)))
        out.append(item)
    return out


def _search_allowed(db: Session, viewer_id: str | None, other_id: str) -> bool:
    """Younger members are found only by other younger members and by adults who share a group with them. With no
    viewer given (older callers), younger members are left out: the protective default."""
    if not deps.is_minor(db, other_id):
        return True
    if viewer_id is None:
        return False
    return deps.teen_pair_allowed(db, viewer_id, other_id)


def search_people(db: Session, text: str, exclude_user_ids=(), limit: int = 20, viewer_id: str | None = None,
                  basis: str | None = None) -> list[dict]:
    """People search over fingerprints. `basis` picks the candidate vector (audit N4):
    - "public" (default when `viewer_id` is given): only what a signed-out stranger may see. Use it for text someone
      typed, so a query can never confirm a hidden attribute.
    - "matching" (default without a viewer): the fingerprint built from every field the member lets matching use;
      for queries the system builds from the asker's own profile (suggestions), like /matching/suggestions.
    Members who turned "appear in search" off are never returned, whoever asks and whatever the basis: this is the one
    text lookup every caller (search, bots, agents, other modules) goes through. /matching/suggestions is separate.
    The `why` line names only what `viewer_id` may see (no viewer: the public view)."""
    qtoks = set(tokenize(text or ""))
    if not qtoks:
        return []  # no word to look for
    basis = basis or ("public" if viewer_id else "matching")
    column = Fingerprint.public_vector if basis == "public" else Fingerprint.vector
    excluded = set(exclude_user_ids)
    pool = textsim.nearest(
        db, embed_one(text.strip()), k=limit * 3 + 10, version=textsim.index_version(), column=column,
        where=[Fingerprint.user_id.not_in(excluded)] if excluded else [],
    )
    users = _active_humans(db, [fp.user_id for fp, _ in pool])
    findable = deps.searchable_ids(db, set(users))
    seen_as = deps.visible_profiles(db, findable & set(users), viewer_id)
    minors = deps.minor_ids(db, set(users)) if deps.own(deps.is_minor) else None  # None: ask per person
    out = []
    for fp, sim in pool:
        if fp.user_id not in findable or sim <= 0:
            continue
        if (minors is None or fp.user_id in minors) and not _search_allowed(db, viewer_id, fp.user_id):
            continue
        t = ranking.visible_terms(seen_as.get(fp.user_id))
        hits = [m for m in sorted(t["methods"] | t["topics"]) if qtoks & set(tokenize(m))]
        if not hits:
            hits = [t["tokens"][k] for k in (fp.keywords or []) if k in qtoks and k in t["tokens"]]
        score = ranking.display_score(sim)
        why = f"Works with {', '.join(hits[:3])}" if hits else "Similar research description" if score > 0.0 else ""
        out.append({"user_id": fp.user_id, "score": score, "why": why})
    return out[:limit]

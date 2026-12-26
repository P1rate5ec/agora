"""Who to ask: teammates (step 1), then opted-in experts verified by their papers (step 2).

Every pick passes the contact rule (moderation.may_reach: standing, blocks, younger members) and skips people who muted
or restricted the asker. Experts are also filtered for conflicts of interest (co-authors, same institution)."""
from __future__ import annotations

import hashlib
import logging
import re
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups as core_groups
from agora.core.config import get_settings
from agora.core.db import cosine
from agora.core.embeddings import embed_one, get_embedder
from agora.core.ids import utcnow
from agora.core.models import User
from agora.modules.moderation import api as moderation

from . import payment
from .models import AuditEvent, Escalation, Expert

log = logging.getLogger("agora.secondopinion")
_WORD = re.compile(r"[a-z0-9][a-z0-9\-]{2,}")
_STOP = {"the", "and", "for", "with", "that", "this", "from", "how", "what", "why", "does", "are", "can", "our",
         "using", "use", "into", "when", "which", "there", "their", "have", "has", "not", "but", "any", "you"}
# mail domains many unrelated people share: never evidence of a common institution
_PUBLIC_MAIL = {"gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com", "yahoo.com", "icloud.com",
                "me.com", "proton.me", "protonmail.com", "aol.com", "gmx.com", "gmx.de", "mail.com", "qq.com",
                "163.com", "126.com", "yandex.com", "zoho.com", "example.org", "example.com"}
# the same providers' other endings: yahoo.co.uk, gmx.at, hotmail.fr
_PUBLIC_NAMES = {d.partition(".")[0] for d in _PUBLIC_MAIL} - {"example", "me", "mail"}
# second-level labels that registries sell or hand out under a country ending: x.ac.uk, x.edu.au, x.co.jp
_SHARED_SECOND = {"ac", "co", "com", "edu", "go", "gob", "gouv", "gov", "govt", "gv", "mil", "ne", "net", "nhs", "nom", "or",
                  "org", "re", "res", "sch", "school", "uni", "univ"}
_KEY_PREFIXES = ("https://orcid.org/", "http://orcid.org/", "https://openalex.org/", "http://openalex.org/")
WEEK = timedelta(days=7)
# groups anyone can walk into, or that only pair two strangers: their members are not "teammates"
NOT_TEAMS = {"discuss", "datafinder_conversation", "interview"}


def terms(text: str) -> set[str]:
    return {w for w in _WORD.findall((text or "").lower()) if w not in _STOP}


# ---------------------------------------------------------------- contact rule
def can_contact(db: Session, asker_id: str, other_id: str) -> bool:
    """Both reachable, no block either way, younger-member rule, and `other` has not muted or restricted the asker."""
    return (moderation.may_reach(db, asker_id, other_id)
            and asker_id not in moderation.muted_ids(db, other_id)
            and asker_id not in moderation.restricted_ids(db, other_id))


def _search_scores(db: Session, text: str, exclude: set[str]) -> dict[str, float]:
    try:
        from agora.modules.matching import api as matching

        rows = matching.search_people(db, text, exclude_user_ids=tuple(exclude), limit=200)
        return {r["user_id"]: float(r.get("score", 0.0)) for r in rows}
    except Exception:  # noqa: BLE001 - ranking only: never a safety check
        return {}


def _active_humans(db: Session, ids: set[str]) -> set[str]:
    if not ids:
        return set()
    rows = db.execute(select(User.id).where(User.id.in_(ids), User.is_agent.is_(False), User.status == "active")).scalars()
    return set(rows)


def team_group_ids(db: Session, esc: Escalation) -> list[str]:
    """The groups step 1 draws from. Discussion groups anyone can join are not "teammates", even when asked from one."""
    mine = [g for g in core_groups.groups_of(db, esc.requester_id) if g.kind not in NOT_TEAMS]
    if esc.group_id:
        return [esc.group_id] if any(g.id == esc.group_id for g in mine) else []
    return [g.id for g in mine]


def is_teammate(db: Session, esc: Escalation, user_id: str) -> bool:
    return any(core_groups.is_member(db, gid, user_id) for gid in team_group_ids(db, esc))


def teammates(db: Session, esc: Escalation, limit: int = 5, exclude: set[str] | None = None) -> list[dict[str, Any]]:
    """Members of the asker's group (or all their groups), ranked by fingerprint relevance to the question."""
    ids: set[str] = set()
    for gid in team_group_ids(db, esc):
        ids.update(core_groups.member_ids(db, gid, humans_only=True))
    exclude = {esc.requester_id, esc.agent_id or ""} | (exclude or set())
    ids = _active_humans(db, ids - exclude)
    scores = _search_scores(db, esc.question, exclude)
    ranked = sorted(ids, key=lambda u: (-scores.get(u, 0.0), u))
    picks: list[dict[str, Any]] = []
    for u in ranked:
        if len(picks) >= limit:
            break
        if can_contact(db, esc.requester_id, u):
            picks.append({"user_id": u, "score": round(scores.get(u, 0.0), 4), "why": {"reason": "teammate"}})
    return picks


# ---------------------------------------------------------------- evidence
def verified_works(db: Session, user_id: str) -> list[dict[str, Any]]:
    """Only works tied to an identity the member proved (`unverified` False). Claims are never a credential."""
    try:
        from agora.modules.integrations import api as integ

        works = integ.works_for(db, user_id) or []
    except Exception:  # noqa: BLE001
        return []
    return [w for w in works if w.get("unverified") is False]


def compute_evidence(db: Session, user_id: str, fields: list[str]) -> dict[str, Any]:
    """Topic-evidence summary from the expert's VERIFIED works: count and the most relevant titles per field."""
    works = verified_works(db, user_id)
    per_field: dict[str, Any] = {}
    for f in fields:
        ft = terms(f)
        hits = []
        for w in works:
            topic_names = " ".join(f"{t.get('name', '')} {t.get('field', '')}"
                                   for t in (w.get("topics") or []) if isinstance(t, dict))
            wt = terms(f"{w.get('title', '')} {w.get('abstract', '') or ''} {topic_names}")
            overlap = len(ft & wt)
            if overlap:
                hits.append((overlap, w.get("year") or 0, w.get("title") or ""))
        hits.sort(reverse=True)
        per_field[f] = {"n": len(hits), "titles": [h[2][:300] for h in hits[:3]]}
    return {"n_works": len(works), "fields": per_field}


def _vector_text(ex: Expert) -> str:
    titles = [t for ev in ((ex.evidence or {}).get("fields") or {}).values() for t in ev.get("titles", [])]
    return " ".join([*(ex.fields or []), *dict.fromkeys(titles)])


def embed_experts(rows: list[Expert]) -> None:
    """Fill in the vectors that are missing or were made from other text or by another model."""
    e = get_embedder()
    model = f"{type(e).__name__}:{e.dim}:{get_settings().embedding_model or ''}\n"
    due = []
    for ex in rows:
        text = _vector_text(ex)
        key = hashlib.sha256((model + text).encode()).hexdigest()
        if ex.vector is None or ex.vector_key != key:
            due.append((ex, text, key))
    for (ex, _, key), vec in zip(due, e.embed([t for _, t, _ in due]) if due else [], strict=True):
        ex.vector, ex.vector_key = vec, key


def is_verified_expert(ex: Expert) -> bool:
    return any(int(v.get("n", 0)) > 0 for v in ((ex.evidence or {}).get("fields") or {}).values())


def question_evidence(expert: Expert, question: str) -> dict[str, Any]:
    """Relevant works for this question: fields whose terms overlap the question."""
    q = terms(question)
    relevant = 0
    titles: list[str] = []
    matched: list[str] = []
    for f, ev in ((expert.evidence or {}).get("fields") or {}).items():
        if int(ev.get("n", 0)) and (terms(f) & q or any(terms(t) & q for t in ev.get("titles", []))):
            relevant += int(ev.get("n", 0))
            titles.extend(ev.get("titles", []))
            matched.append(f)
    return {"relevant_works": relevant, "titles": list(dict.fromkeys(titles))[:3], "fields": matched}


def credentials(db: Session, user_id: str, question: str = "") -> dict[str, Any]:
    """What is shown with an answer: name and paper evidence. Never the pen name (that would tie it to the person)."""
    ex = db.execute(select(Expert).where(Expert.user_id == user_id)).scalar_one_or_none()
    user = db.get(User, user_id)
    gone = user is None or user.status in ("deleted", "banned")
    out: dict[str, Any] = {"user_id": user_id, "display_name": "A former member" if gone else user.display_name,
                           "is_registered_expert": ex is not None and not gone}
    if ex is not None and not gone:
        out["fields"] = list(ex.fields or [])
        out["verified"] = is_verified_expert(ex)
        out["evidence"] = question_evidence(ex, question)
        out["quality"] = quality(ex)
    return out


def quality(ex: Expert) -> dict[str, Any]:
    decided = ex.accepted_count + ex.rejected_count
    return {"answers": ex.answers_count, "acceptance_rate": round(ex.accepted_count / decided, 3) if decided else None,
            "disputes": ex.disputes_count,
            "avg_response_minutes": round(ex.total_response_seconds / ex.answers_count / 60, 1)
            if ex.answers_count else None}


# ---------------------------------------------------------------- conflicts of interest
def norm_institution(name: str) -> str:
    words = re.findall(r"\w+", (name or "").casefold())
    return " ".join(w for w in words if w not in ("the", "of", "at"))


def registrable(domain: str) -> str:
    """The part an institution registers: cs.x.edu -> x.edu, mail.x.ac.uk -> x.ac.uk."""
    labels = [x for x in domain.lower().split(".") if x]
    shared = len(labels) > 2 and len(labels[-1]) == 2 and labels[-2] in _SHARED_SECOND
    return ".".join(labels[-3 if shared else -2:])


def _mail_domain(user: User | None) -> str:
    domain = registrable(((user.email or "") if user else "").rpartition("@")[2])
    return "" if domain in _PUBLIC_MAIL or domain.partition(".")[0] in _PUBLIC_NAMES else domain


def _key(k: str) -> str:
    s = (k or "").strip().lower()
    for prefix in _KEY_PREFIXES:
        if s.startswith(prefix):
            return s[len(prefix):]
    return s


def coauthor_tie(db: Session, a: str, b: str) -> bool:
    """Co-authorship from any imported work, verified or not: exclusion errs on the safe side. Fails closed."""
    try:
        from agora.modules.integrations import api as integ
        from agora.modules.matching import api as matching

        for x, y in ((a, b), (b, a)):
            own = integ.own_author_keys(db, x)
            if own & {_key(k) for k in integ.coauthor_keys(db, y)}:
                return True
        return matching.coauthor_conflict(db, a, [b], "the asker") is not None
    except Exception as exc:  # noqa: BLE001 - "cannot check" is never "no conflict"
        log.warning("co-author check failed: %s", type(exc).__name__)
        return True


def conflicted(db: Session, esc: Escalation, ex: Expert) -> bool:
    asker = db.get(User, esc.requester_id)
    mine = db.execute(select(Expert.institution).where(Expert.user_id == esc.requester_id)).scalar_one_or_none()
    bad = {n for n in (norm_institution(i) for i in [*(esc.exclude_institutions or []), mine or ""]) if n}
    if norm_institution(ex.institution) in bad:
        return True
    domain = _mail_domain(asker)
    if domain and domain == _mail_domain(db.get(User, ex.user_id)):
        return True
    return coauthor_tie(db, ex.user_id, esc.requester_id)


def claims_this_week(db: Session, user_id: str) -> int:
    """Outside questions taken; helping one's own team does not use up the weekly number."""
    rows = db.execute(select(AuditEvent.details).where(
        AuditEvent.actor_id == user_id, AuditEvent.action == "claimed",
        AuditEvent.created_at >= utcnow() - WEEK)).scalars()
    return sum((d or {}).get("step") != "team" for d in rows)


def experts(db: Session, esc: Escalation, limit: int = 5, exclude: set[str] | None = None) -> list[dict[str, Any]]:
    """Verified outside experts, ranked by relevance, verification strength, acceptance rate and response time."""
    skip = {esc.requester_id, esc.agent_id or ""} | (exclude or set())
    for gid in team_group_ids(db, esc):  # a teammate who was not among the first asked is still not an outsider
        skip.update(core_groups.member_ids(db, gid, humans_only=True))
    paid = payment.paid_enabled()
    rows = db.execute(select(Expert).where(Expert.available.is_(True))).scalars().all()
    active = _active_humans(db, {r.user_id for r in rows})
    rows = [ex for ex in rows if ex.user_id not in skip and ex.user_id in active and is_verified_expert(ex)]
    embed_experts(rows)
    qv = embed_one(esc.question)
    search = _search_scores(db, esc.question, skip)
    scored: list[tuple[float, str, Expert, dict[str, Any]]] = []
    for ex in rows:
        if paid and ex.price_minor > esc.max_price_minor:  # with paid answers off every expert answers free
            continue
        if esc.confidential and not ex.accepts_confidential:
            continue
        ev = question_evidence(ex, esc.question)
        relevance = max(cosine(qv, ex.vector or []) if ex.vector is not None else 0.0, search.get(ex.user_id, 0.0))
        verification = min(ev["relevant_works"], 10) / 10
        q = quality(ex)
        acc = q["acceptance_rate"] if q["acceptance_rate"] is not None else 0.5
        speed = 1.0 / (1.0 + (q["avg_response_minutes"] or 60) / 60)
        penalty = 0.1 * min(ex.disputes_count, 5)
        score = 0.45 * relevance + 0.3 * verification + 0.15 * acc + 0.1 * speed - penalty
        scored.append((score, ex.user_id, ex, ev))
    scored.sort(key=lambda r: (-r[0], r[1]))
    picks: list[dict[str, Any]] = []
    for score, uid, ex, ev in scored:  # the costlier checks only until the list is full
        if len(picks) >= limit:
            break
        if claims_this_week(db, uid) >= ex.weekly_cap or not can_contact(db, esc.requester_id, uid):
            continue
        if conflicted(db, esc, ex):
            continue
        # `topic` is the expert's OWN declared field: the only hint a confidential teaser may carry
        topic = (ev["fields"] or list(ex.fields or []) or [""])[0]
        picks.append({"user_id": uid, "score": round(score, 4),
                      "why": {"reason": "verified expert", "relevant_works": ev["relevant_works"], "topic": topic,
                              "price_minor": ex.price_minor if paid else 0}})
    return picks

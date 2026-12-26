"""A group's data cards: descriptors only, never data. Only members see their group's cards."""
from __future__ import annotations

import hashlib

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core import groups as core_groups
from agora.core.config import get_settings
from agora.core.embeddings import get_embedder
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.models import Group
from agora.modules.moderation import api as moderation

from .models import DataCard

SIZE_BUCKETS = ("small", "medium", "large", "very_large")
ACCESS_TERMS = ("open", "on_request", "collaboration", "paid", "restricted")
RIGHTS = ("group", "institution", "unclear")
# anyone can walk into these, or they only pair two people: they hold no data of their own
NOT_HOLDERS = ("discuss", "datafinder_conversation", "interview")
CARDS_PER_GROUP = 50
CARDS_PER_DAY = 20


def holder_group(db: Session, group_id: str, user_id: str) -> Group:
    """The group, for a member of it. Non-members get the same 403 whether or not it exists."""
    core_groups.require_member(db, group_id, user_id)
    return core_groups.get_group(db, group_id)


def may_decide(db: Session, card: DataCard | None, group_id: str, user_id: str) -> bool:
    """Naming the group exposes every member, so only a group admin or the member who described the data decides."""
    m = core_groups.membership(db, group_id, user_id)
    return m is not None and (m.role == "admin" or (card is not None and card.created_by == user_id))


def card_out(db: Session, c: DataCard, viewer_id: str | None = None) -> dict:
    out = {"id": c.id, "group_id": c.group_id, "modality": c.modality, "organism": c.organism,
           "size_bucket": c.size_bucket, "conditions": c.conditions, "share_conditions": c.share_conditions,
           "access_terms": c.access_terms, "rights_status": c.rights_status, "active": c.active}
    if viewer_id:
        out["can_remove"] = c.active and may_decide(db, c, c.group_id, viewer_id)
    return out


def descriptor(c: DataCard) -> dict:
    """What someone outside the group may see."""
    return {"modality": c.modality, "organism": c.organism, "size_bucket": c.size_bucket,
            "conditions": list(c.conditions or []) if c.share_conditions else [], "access_terms": c.access_terms}


def search_text(c: DataCard) -> str:
    return " ".join([c.modality, c.organism, *descriptor(c)["conditions"]])


def model_key() -> str:
    """Names the embedding model in use: vectors made by another one are not comparable."""
    e = get_embedder()
    name = f"{type(e).__name__}:{e.dim}:{get_settings().embedding_model or ''}"
    return hashlib.sha256(name.encode()).hexdigest()[:12]


def embed_cards(rows: list[DataCard]) -> None:
    """(Re)make the vectors from exactly what a searcher may see."""
    texts = [search_text(c) for c in rows]
    model = model_key()
    for c, text, vec in zip(rows, texts, get_embedder().embed(texts) if texts else [], strict=True):
        c.vector, c.vector_key = vec, f"{model}:{hashlib.sha256(text.encode()).hexdigest()[:40]}"


def refresh_vectors(db: Session, limit: int = 200) -> int:
    """Embed cards again whose vector is from before details were private, or from another model."""
    rows = list(db.execute(select(DataCard).where(
        DataCard.active.is_(True), DataCard.vector_key.not_like(f"{model_key()}:%"))
        .order_by(DataCard.id).limit(limit).with_for_update(skip_locked=True)).scalars())
    embed_cards(rows)
    db.flush()
    return len(rows)


def add_card(db: Session, group_id: str, user_id: str, modality: str, organism: str, size_bucket: str,
             conditions: list[str], access_terms: str, rights_status: str = "unclear",
             share_conditions: bool = False) -> dict:
    group = holder_group(db, group_id, user_id)
    if group.kind in NOT_HOLDERS or group.status != "open":
        raise BadRequest("this group cannot list data")
    if size_bucket not in SIZE_BUCKETS:
        raise BadRequest(f"size_bucket must be one of {', '.join(SIZE_BUCKETS)}")
    if access_terms not in ACCESS_TERMS:
        raise BadRequest(f"access_terms must be one of {', '.join(ACCESS_TERMS)}")
    if rights_status not in RIGHTS:
        raise BadRequest(f"rights_status must be one of {', '.join(RIGHTS)}")
    modality, organism = modality.strip()[:100], organism.strip()[:100]
    if not modality:
        raise BadRequest("say what kind of data it is")
    conditions = list(dict.fromkeys(x.strip()[:100] for x in conditions if x.strip()))[:10]
    ok, reasons = moderation.check_text(" ".join([modality, organism, *conditions]))
    if not ok:
        from agora.modules.moderation.api import plain_reasons

        raise BadRequest("text not allowed: " + plain_reasons(reasons))
    active = db.execute(select(func.count()).select_from(DataCard).where(
        DataCard.group_id == group_id, DataCard.active.is_(True))).scalar_one()
    if active >= CARDS_PER_GROUP:
        raise Conflict(f"a group can list at most {CARDS_PER_GROUP} datasets")
    if not moderation.allow_action(db, user_id, "datafinder.card", CARDS_PER_DAY, 86400):
        raise Conflict("too many new data cards today")
    c = DataCard(group_id=group_id, created_by=user_id, modality=modality, organism=organism, size_bucket=size_bucket,
                 conditions=conditions, share_conditions=share_conditions, access_terms=access_terms,
                 rights_status=rights_status, active=True)
    embed_cards([c])
    db.add(c)
    db.flush()
    return card_out(db, c, user_id)


def list_cards(db: Session, group_id: str, user_id: str) -> list[dict]:
    holder_group(db, group_id, user_id)
    rows = db.execute(select(DataCard).where(DataCard.group_id == group_id)
                      .order_by(DataCard.active.desc(), DataCard.created_at.desc(), DataCard.id).limit(200)).scalars()
    return [card_out(db, c, user_id) for c in rows]


def retire_card(db: Session, card_id: str, user_id: str) -> dict:
    c = db.get(DataCard, card_id)
    if c is None or not core_groups.is_member(db, c.group_id, user_id):
        raise NotFound("card not found")
    if not may_decide(db, c, c.group_id, user_id):
        raise Forbidden("only a group admin or the member who added it can remove this")
    c.active = False
    db.flush()
    return card_out(db, c, user_id)

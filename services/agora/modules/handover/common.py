"""Small helpers shared by the handover files."""
from __future__ import annotations

from sqlalchemy.orm import Session

from agora.core.errors import BadRequest
from agora.core.models import Group, User


def group_name(db: Session, group_id: str) -> str:
    g = db.get(Group, group_id)
    return g.name if g is not None else "a group"


def person_name(db: Session, user_id: str | None) -> str:
    u = db.get(User, user_id) if user_id else None
    return (u.display_name or "A member") if u is not None else "A former member"


def require_clean(*texts: str) -> None:
    """Refuse text other people will read when the content filter rejects it."""
    from agora.modules.moderation import api as moderation

    allowed, _ = moderation.check_text("\n".join(t for t in texts if t))
    if not allowed:
        raise BadRequest("This text cannot be shared as written. Please remove abusive wording, spam or contact "
                         "details that ask people to move elsewhere.")

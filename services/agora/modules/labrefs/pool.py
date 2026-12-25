"""Who can be asked about a lab, and what may be said about that. The rules that keep people from being found:

- at least MIN_POOL different people (counted by ORCID iD, so one person with two accounts is one) or nobody is asked;
- the public yes/no (`Lab.pool_open`) is recomputed once a week for everybody at once. It never depends on who looks,
  and it does not move when one person joins, leaves, blocks somebody or closes their account;
- a member who blocked the asker is never asked by them. The asker's own blocks change nothing: whoever could take
  people out of the question one by one could see who had answered;
- once somebody was asked, no block changes anything (`may_continue`): an answer, a name or a message that stops
  coming when you block the right person says who it was;
- when the live check at the moment of asking fails, the asker is not told: an inquiry nobody received looks exactly
  like one nobody answered."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.ids import utcnow
from agora.core.models import User

from . import orcid
from .models import Affiliation, Barred, Lab

MIN_POOL = 3
PUBLISH_EVERY = timedelta(days=7)


def barred_ids(db: Session, ids: list[str]) -> set[str]:
    return set(db.execute(select(Barred.user_id).where(Barred.user_id.in_(ids))).scalars()) if ids else set()


def willing(db: Session, lab: Lab) -> dict[str, str]:
    """{user id: ORCID iD} of verified members open to questions whose account is in good standing; never the lab head."""
    from agora.modules.moderation import api as mod

    ids = list(db.execute(select(Affiliation.user_id).where(
        Affiliation.lab_id == lab.id, Affiliation.open_to_questions.is_(True), Affiliation.verified_at.is_not(None))).scalars())
    if not ids:
        return {}
    ok = mod.reachable_ids(db, ids) - barred_ids(db, ids)
    out, seen = {}, {lab.pi_orcid}
    for u in db.execute(select(User).where(User.id.in_(ok), User.is_agent.is_(False)).order_by(User.created_at, User.id)).scalars():
        iD = orcid.normalise(u.orcid)
        if iD and iD not in seen:
            seen.add(iD)
            out[u.id] = iD
    return out


def may_continue(db: Session, a: str, b: str) -> bool:
    """The shared contact rule without its block part: both accounts in good standing, nobody barred, and the rule for
    younger members."""
    from agora.modules.moderation import api as mod

    return bool(a and b) and mod.reachable_ids(db, [a, b]) == {a, b} and not barred_ids(db, [a, b]) and mod.teen_pair_allowed(db, a, b)


def to_ask(db: Session, lab: Lab, candidate_id: str) -> list[str]:
    """The people who get this inquiry, or [] when fewer than MIN_POOL could."""
    from agora.modules.moderation import api as mod

    refused = mod.blocked_by(db, candidate_id)
    ids = [u for u in willing(db, lab) if u != candidate_id and u not in refused and may_continue(db, candidate_id, u)]
    return ids if len(ids) >= MIN_POOL else []


def publish(db: Session, lab: Lab, now: datetime | None = None) -> None:
    lab.pool_open = not lab.hidden and len(willing(db, lab)) >= MIN_POOL
    lab.pool_checked_at = now or utcnow()

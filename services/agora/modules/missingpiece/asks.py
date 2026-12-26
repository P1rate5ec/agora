"""Opportunities: "ask people who fit". Someone looking for a team may only be shown people whose PUBLIC profile fits
(opportunity.py), which with careful profiles is often nobody. Here Agora ranks with everything each member lets matching
use, asks the best few in private under the same rule and weekly budget as Missing Piece (contact.py), and the person who
asked learns only how many were asked, and who once someone answers "I'm interested"."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.ids import utcnow
from agora.core.notify import notify

from . import contact
from . import opportunity as opp
from . import service as mp
from .models import Opportunity, OpportunityAsk, TeamInvite

BATCH = 5
MAX_ASKED = 15  # per person looking for a team, per opportunity
AGAIN_AFTER = timedelta(hours=72)  # give the first ones time to answer
ASK_PER_DAY = 5


def _aware(t: datetime) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def _sent(db: Session, opp_id: str, asker_id: str) -> list[OpportunityAsk]:
    return list(db.scalars(select(OpportunityAsk).where(OpportunityAsk.opportunity_id == opp_id, OpportunityAsk.asker_id == asker_id)
                           .order_by(OpportunityAsk.created_at, OpportunityAsk.id)))


def _next_at(rows: list[OpportunityAsk]) -> datetime | None:
    """When more people may be asked; None: now."""
    if not rows:
        return None
    at = _aware(rows[-1].created_at) + AGAIN_AFTER
    return at if at > utcnow() else None


def _view(db: Session, o: Opportunity, asker_id: str, rows: list[OpportunityAsk]) -> dict:
    yes = [r for r in rows if r.status == "interested"]
    names = contact.shown_to(db, asker_id, [r.user_id for r in yes])
    invited = set(db.scalars(select(TeamInvite.user_id).where(TeamInvite.opportunity_id == o.id, TeamInvite.inviter_id == asker_id)))
    after = _next_at(rows)
    team = opp.team_group(db, o.id, asker_id)
    return {"opportunity_id": o.id, "asked": len(rows),
            "interested": [{"user_id": r.user_id, "display_name": names[r.user_id], "why": r.why, "invited": r.user_id in invited}
                           for r in yes if r.user_id in names],
            "can_ask": opp.is_open(o) and after is None and len(rows) < MAX_ASKED,
            "next_ask_at": after.isoformat() if after and len(rows) < MAX_ASKED else None,
            "team": {"group_id": team.id, "name": team.name} if team else None}


def status(db: Session, opp_id: str, asker_id: str) -> dict:
    o = opp.get(db, opp_id, asker_id)
    return _view(db, o, asker_id, _sent(db, o.id, asker_id))


def ask(db: Session, opp_id: str, asker_id: str) -> dict:
    """Ask the next few who fit. Nobody is named, not even when nobody could be asked."""
    o = opp.get(db, opp_id, asker_id)
    if not opp.is_open(o):
        raise Conflict("opportunity closed")
    contact.limit(db, asker_id, "team_ask", ASK_PER_DAY, "asking for team mates")  # also serializes this person's asks
    contact.lock_budgets(db)
    rows = _sent(db, o.id, asker_id)
    if len(rows) >= MAX_ASKED:
        raise BadRequest(f"you asked {MAX_ASKED} people about this already")
    if _next_at(rows) is not None:
        raise Conflict("give the people you asked three days to answer first")
    about = opp.opp_text(o)
    skip = {asker_id, o.poster_id} | {r.user_id for r in rows} | set(db.scalars(select(TeamInvite.user_id).where(
        TeamInvite.opportunity_id == o.id, TeamInvite.inviter_id == asker_id)))
    want = min(BATCH, MAX_ASKED - len(rows))
    now, made = utcnow(), 0
    for hit in mp.search_people(db, about, skip, want * 6 + 10, asker_id, basis="matching"):
        uid = hit["user_id"]
        if made >= want:
            break
        said = "no" if uid in skip else contact.verdict(db, asker_id, uid, about)
        if (said == "no" or (o.poster_id != asker_id and contact.one_shown(db, uid, o.poster_id) is None)
                or contact.pings_this_week(db, uid, now, asker_id) >= contact.WEEKLY_PING_CAP):
            continue
        skip.add(uid)
        row = OpportunityAsk(opportunity_id=o.id, asker_id=asker_id, user_id=uid, why=hit.get("why", ""), created_at=now,
                             status="asked" if said == "ask" else contact.WITHHELD)
        try:
            with db.begin_nested():
                db.add(row)
                db.flush()
        except IntegrityError:  # asked by a parallel request
            continue
        made += 1
        if said != "ask":
            continue
        notify(db, uid, "missingpiece.team_ask", "Someone is looking for a team, and your work fits",
               "Open it to see who and for what. They see your name only if you say you are interested.",
               {"ask_id": row.id, "opportunity_id": o.id, "actor_id": asker_id})
    return _view(db, o, asker_id, _sent(db, o.id, asker_id))


def received(db: Session, user_id: str, limit: int = 50, offset: int = 0) -> list[dict]:
    """What I was asked and have not turned down, for calls that are still open."""
    q = select(OpportunityAsk, Opportunity).join(Opportunity, Opportunity.id == OpportunityAsk.opportunity_id).where(
        OpportunityAsk.user_id == user_id, OpportunityAsk.status.not_in(("declined", contact.WITHHELD)), Opportunity.status == "open").order_by(
        OpportunityAsk.created_at.desc(), OpportunityAsk.id)

    def show(pairs: list) -> list[dict]:
        names = contact.shown_to(db, user_id, [a.asker_id for a, _o in pairs] + [o.poster_id for _a, o in pairs])
        invited = {(oid, uid) for oid, uid in db.execute(select(TeamInvite.opportunity_id, TeamInvite.inviter_id).where(TeamInvite.user_id == user_id))}
        return [{"ask_id": a.id, "asker_id": a.asker_id, "asker_name": names[a.asker_id], "why": a.why, "status": a.status,
                 "created_at": a.created_at, "opportunity": opp.view(o)}
                for a, o in pairs if a.asker_id in names and o.poster_id in names and opp.is_open(o)
                and (o.id, a.asker_id) not in invited]  # an invite took its place

    return contact.visible_page(lambda at, n: list(db.execute(q.limit(n).offset(at)).all()), show, limit, offset)


def sent(db: Session, asker_id: str) -> list[dict]:
    """The opportunities I asked people about, newest first, with who is interested."""
    by: dict[str, list[OpportunityAsk]] = {}
    for r in db.scalars(select(OpportunityAsk).where(OpportunityAsk.asker_id == asker_id)
                        .order_by(OpportunityAsk.created_at, OpportunityAsk.id)):
        by.setdefault(r.opportunity_id, []).append(r)
    opps = {o.id: o for o in db.scalars(select(Opportunity).where(Opportunity.id.in_(by)))} if by else {}
    names = contact.shown_to(db, asker_id, [o.poster_id for o in opps.values()])
    newest = sorted((o for o in opps.values() if o.poster_id in names and opp.is_open(o)),
                    key=lambda o: _aware(by[o.id][-1].created_at), reverse=True)[:50]
    return [{"opportunity": {**opp.view(o), "poster_name": names[o.poster_id], "mine": o.poster_id == asker_id},
             **_view(db, o, asker_id, by[o.id])} for o in newest]


def answer(db: Session, ask_id: str, user_id: str, interested: bool) -> dict:
    """Yes shows my name to the person who asked, and nothing else; I join only when I accept an invite. A no is
    never shown to them, and a yes can be taken back."""
    db.flush()
    row = db.get(OpportunityAsk, ask_id, with_for_update=True, populate_existing=True)
    if row is None or row.user_id != user_id or row.status == contact.WITHHELD:
        raise NotFound("not found")
    o = db.get(Opportunity, row.opportunity_id)
    if interested:
        if o is None or not contact.mod().may_reach(db, row.asker_id, user_id):
            raise NotFound("not found")
        if not opp.is_open(o):
            raise Conflict("opportunity closed")
    row.status = "interested" if interested else "declined"
    first = interested and row.interested_at is None
    if first:
        row.interested_at = utcnow()
    db.flush()
    if first:  # once per person, however often they change their mind
        notify(db, row.asker_id, "missingpiece.team_interest", "Someone is interested in your team", "Open your teams to see who.",
               {"ask_id": row.id, "opportunity_id": row.opportunity_id, "actor_id": user_id})
    return {"status": row.status}

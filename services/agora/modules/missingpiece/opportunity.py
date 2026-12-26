"""Opportunity team-builder: grant calls, conferences, postdocs and jobs matched to profiles."""
from __future__ import annotations

from datetime import date
from functools import lru_cache

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.db import cosine
from agora.core.embeddings import embed_one, get_embedder
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.models import Group, User
from agora.core.notify import notify

from . import contact
from . import service as mp
from .models import Opportunity, OpportunityAsk, TeamInvite

KINDS = {"grant", "conference", "postdoc", "job"}
MAX_TEAM = 8
SCAN = 300  # newest open opportunities considered for one member's list
CREATE_PER_DAY = 10
TEAMS_PER_DAY = 5
TEAM_TRIES_PER_DAY = 20  # refused ones count here (router.py)
CANNOT_INVITE = "only matched, compatible people can be invited"


def opp_text(o: Opportunity) -> str:
    return " ".join([o.title, o.description, " ".join(o.fields or [])])


@lru_cache(maxsize=1024)
def _vector(_model: tuple[str, int], text: str) -> tuple[float, ...]:
    """Opportunity texts are the same for every member: embed each once per process, not once per page view."""
    return tuple(embed_one(text))


def view(o: Opportunity) -> dict:
    return {"id": o.id, "poster_id": o.poster_id, "kind": o.kind, "title": o.title, "description": o.description,
            "fields": o.fields, "deadline": o.deadline.isoformat() if o.deadline else None, "url": o.url,
            "status": o.status, "created_at": o.created_at}


def _today() -> date:
    return utcnow().date()


def is_open(o: Opportunity) -> bool:
    return o.status == "open" and (o.deadline is None or o.deadline >= _today())


def create(db: Session, poster_id: str, kind: str, title: str, description: str = "", fields: list[str] | None = None,
           deadline: date | None = None, url: str = "") -> Opportunity:
    if kind not in KINDS:
        raise BadRequest("kind must be one of " + ", ".join(sorted(KINDS)))
    if not title.strip():
        raise BadRequest("title required")
    if url and not url.startswith(("https://", "http://")):
        raise BadRequest("url must be http(s)")
    if deadline and deadline < _today():
        raise BadRequest("the deadline has already passed")
    fields = list(dict.fromkeys(f.strip() for f in fields or [] if f.strip()))[:20]
    mp.check_text(title, description, " ".join(fields))
    contact.limit(db, poster_id, "opportunity", CREATE_PER_DAY, "new opportunities")
    o = Opportunity(poster_id=poster_id, kind=kind, title=title.strip(), description=description.strip(),
                    fields=fields, deadline=deadline, url=url)
    db.add(o)
    db.flush()
    return o


def get(db: Session, opp_id: str, viewer_id: str) -> Opportunity:
    """The opportunity as a member who may see its poster; NotFound otherwise."""
    o = db.get(Opportunity, opp_id)
    if o is None or contact.one_shown(db, viewer_id, o.poster_id) is None:
        raise NotFound("opportunity not found")
    return o


def close(db: Session, opp_id: str, user_id: str) -> Opportunity:
    o = db.get(Opportunity, opp_id)
    if o is None or o.poster_id != user_id:
        raise NotFound("opportunity not found")
    o.status = "closed"
    db.flush()
    return o


def _hits(db: Session, o: Opportunity, viewer_id: str, limit: int) -> list[dict]:
    """People search as the viewer, over what each person shows publicly: an opportunity is text someone typed, so it
    must not be able to test who has a hidden field."""
    return [h for h in mp.search_people(db, opp_text(o), {viewer_id, o.poster_id}, limit, viewer_id)
            if h["user_id"] not in (viewer_id, o.poster_id)]


def matches(db: Session, opp_id: str, viewer_id: str, limit: int = 20) -> list[dict]:
    """People matched to the opportunity whom the viewer may invite now (never the viewer or the poster)."""
    o = get(db, opp_id, viewer_id)
    if not is_open(o):
        return []
    hits = _hits(db, o, viewer_id, limit * 2)
    names = contact.shown_to(db, viewer_id, [h["user_id"] for h in hits])
    out = []
    for h in hits:
        uid = h["user_id"]
        if len(out) < limit and uid in names and contact.may_ask(db, viewer_id, uid, opp_text(o)):
            out.append({"user_id": uid, "display_name": names[uid], "score": h.get("score", 0.0), "why": h.get("why", "")})
    return out


def for_user(db: Session, user_id: str, limit: int = 20, offset: int = 0) -> list[dict]:
    """Open opportunities, the ones closest to the member's own profile first."""
    from agora.modules.profile import api as p

    ptxt = p.profile_text(db, user_id) or ""
    rows = list(db.execute(select(Opportunity).join(User, User.id == Opportunity.poster_id).where(
        Opportunity.status == "open", User.status == "active",
        Opportunity.deadline.is_(None) | (Opportunity.deadline >= _today()))
        .order_by(Opportunity.created_at.desc(), Opportunity.id).limit(SCAN)).scalars())
    names = contact.shown_to(db, user_id, [o.poster_id for o in rows])
    pv = embed_one(ptxt) if ptxt.strip() else None
    model = (type(get_embedder()).__name__, id(get_embedder()))
    scored = [{**view(o), "poster_name": names[o.poster_id], "mine": o.poster_id == user_id,
               "score": round(cosine(pv, list(_vector(model, opp_text(o)))), 4) if pv else 0.0}
              for o in rows if o.poster_id in names]
    scored.sort(key=lambda r: r["score"], reverse=True)
    return scored[offset:offset + limit]


def mine(db: Session, user_id: str, limit: int = 50, offset: int = 0) -> list[dict]:
    """Everything I shared, closed and past ones included."""
    rows = db.execute(select(Opportunity).where(Opportunity.poster_id == user_id)
                      .order_by(Opportunity.created_at.desc(), Opportunity.id).limit(limit).offset(offset)).scalars()
    return [{**view(o), "mine": True, "open": is_open(o)} for o in rows]


def team_group(db: Session, opp_id: str, creator_id: str) -> Group | None:
    """The newest team this person made for this opportunity and still runs."""
    for gid in db.scalars(select(TeamInvite.group_id).where(TeamInvite.opportunity_id == opp_id, TeamInvite.inviter_id == creator_id)
                          .order_by(TeamInvite.created_at.desc())).unique():
        m = groups.membership(db, gid, creator_id)
        if m is not None and m.role == "admin":
            return db.get(Group, gid)
    return None


def form_team(db: Session, opp_id: str, creator_id: str, user_ids: list[str], name: str = "", group_id: str | None = None) -> dict:
    """Create a group with the creator (or take the team they already made for this) and invite selected people: public matches, and people who said they are
    interested. Each is added only when they accept. Two selected people who blocked each other are nobody's business
    here: nothing is said, and groups.admit lets only the first of them in."""
    o = get(db, opp_id, creator_id)
    if not is_open(o):
        raise Conflict("opportunity closed")
    selected = [u for u in dict.fromkeys(user_ids) if u != creator_id]
    if not selected or len(selected) > MAX_TEAM:
        raise BadRequest(f"select 1 to {MAX_TEAM} people")
    mp.check_text(name)
    contact.limit(db, creator_id, "team", TEAMS_PER_DAY, "new teams")
    group = team_group(db, o.id, creator_id) if group_id else None
    if group_id and (group is None or group.id != group_id):
        raise NotFound("team not found")
    if group and db.scalar(select(TeamInvite.id).where(TeamInvite.group_id == group.id, TeamInvite.user_id.in_(selected)).limit(1)):
        raise Conflict("someone you picked was already invited to this team")
    found = {h["user_id"] for h in _hits(db, o, creator_id, 200)}
    contact.lock_budgets(db)
    said_yes = set(db.scalars(select(OpportunityAsk.user_id).where(
        OpportunityAsk.opportunity_id == o.id, OpportunityAsk.asker_id == creator_id, OpportunityAsk.status == "interested")))
    archived = select(Group.id).where(Group.status == "archived")
    if db.scalar(select(TeamInvite.id).where(  # one open invite at a time, and a no is final for this opportunity
            TeamInvite.opportunity_id == o.id, TeamInvite.inviter_id == creator_id, TeamInvite.user_id.in_(selected),
            (TeamInvite.status == "declined") | ((TeamInvite.status == "invited") & TeamInvite.group_id.not_in(archived))).limit(1)):
        raise Conflict("someone you picked was already invited for this opportunity")
    for uid in selected:  # asked again now: someone may have blocked, muted or opted out since the list was shown
        if uid in said_yes:
            if not contact.mod().may_reach(db, creator_id, uid):
                raise BadRequest(CANNOT_INVITE)
        elif (uid not in found or not contact.may_ask(db, creator_id, uid, opp_text(o))
                or contact.team_invites_this_week(db, uid) >= contact.WEEKLY_TEAM_INVITE_CAP):
            raise BadRequest(CANNOT_INVITE)
    group = group or groups.create_group(db, name.strip() or f"Team: {o.title}"[:200], creator_id, [], description=o.description[:1000],
                                         kind="team", meta={"opportunity_id": o.id})
    invites = []
    for uid in selected:
        inv = TeamInvite(opportunity_id=o.id, group_id=group.id, inviter_id=creator_id, user_id=uid)
        db.add(inv)
        db.flush()
        invites.append(inv.id)
        notify(db, uid, "missingpiece.team_invite", "You were invited to form a team", "Open it to see who and for what.",
               {"invite_id": inv.id, "opportunity_id": o.id, "actor_id": creator_id})
    return {"group_id": group.id, "invite_ids": invites}


def answer_invite(db: Session, invite_id: str, user_id: str, accept: bool) -> dict:
    db.flush()
    inv = db.get(TeamInvite, invite_id, with_for_update=True, populate_existing=True)  # a double tap answers once
    if inv is None or inv.user_id != user_id:
        raise NotFound("invite not found")
    if inv.status != "invited":
        raise Conflict("already answered")
    if accept and not contact.mod().may_reach(db, inv.inviter_id, user_id):
        raise NotFound("invite not found")
    inv.status = "accepted" if accept else "declined"
    if not accept:  # a no to the team takes back the "I'm interested" that led to it
        db.execute(update(OpportunityAsk).where(
            OpportunityAsk.opportunity_id == inv.opportunity_id, OpportunityAsk.asker_id == inv.inviter_id,
            OpportunityAsk.user_id == user_id, OpportunityAsk.status == "interested").values(status="declined"))
    if accept:
        try:
            mp.groups_api().admit(db, inv.group_id, user_id, via="invite", by_user_id=inv.inviter_id)
        except Forbidden:  # a ban, or a block with someone already in: never say which
            raise Conflict("this team cannot take you in any more") from None
        notify(db, inv.inviter_id, "missingpiece.team_answer", "Someone joined your team", "Open your teams to see who.",
               {"invite_id": inv.id, "actor_id": user_id})
    return {"status": inv.status, "group_id": inv.group_id if accept else None}


def _opps(db: Session, ids: set[str]) -> dict[str, Opportunity]:
    return {o.id: o for o in db.scalars(select(Opportunity).where(Opportunity.id.in_(ids)))} if ids else {}


def my_invites(db: Session, user_id: str) -> list[dict]:
    q = select(TeamInvite).where(TeamInvite.user_id == user_id, TeamInvite.status == "invited").order_by(
        TeamInvite.created_at.desc(), TeamInvite.id)
    return contact.visible_page(lambda at, n: list(db.scalars(q.limit(n).offset(at))), lambda rows: _invite_views(db, rows, user_id), 50, 0)


def _invite_views(db: Session, rows: list[TeamInvite], user_id: str) -> list[dict]:
    names, opps = contact.shown_to(db, user_id, [r.inviter_id for r in rows]), _opps(db, {r.opportunity_id for r in rows})
    archived = set(db.scalars(select(Group.id).where(Group.id.in_([r.group_id for r in rows]), Group.status == "archived")))
    out = []
    for r in rows:
        o = opps.get(r.opportunity_id)
        if r.inviter_id not in names or r.group_id in archived:
            continue
        out.append({"invite_id": r.id, "opportunity_id": r.opportunity_id, "opportunity_title": o.title if o else "",
                    "opportunity_kind": o.kind if o else None, "deadline": o.deadline.isoformat() if o and o.deadline else None,
                    "url": o.url if o else "", "group_id": r.group_id, "inviter_id": r.inviter_id,
                    "inviter_name": names[r.inviter_id], "status": r.status, "created_at": r.created_at})
    return out


def my_teams(db: Session, user_id: str) -> list[dict]:
    """Teams I started: who was invited and what they answered."""
    rows = list(db.execute(select(TeamInvite).where(TeamInvite.inviter_id == user_id)
                           .order_by(TeamInvite.created_at.desc()).limit(200)).scalars())
    names, opps = contact.shown_to(db, user_id, [r.user_id for r in rows]), _opps(db, {r.opportunity_id for r in rows})
    grp = {g.id: g for g in db.scalars(select(Group).where(Group.id.in_([r.group_id for r in rows])))}
    out: dict[str, dict] = {}
    for r in rows:
        if r.group_id not in grp:
            continue
        o = opps.get(r.opportunity_id)
        team = out.setdefault(r.group_id, {"group_id": r.group_id, "name": grp[r.group_id].name,
                                           "opportunity_title": o.title if o else "", "created_at": r.created_at, "people": []})
        if r.user_id in names:
            team["people"].append({"user_id": r.user_id, "display_name": names[r.user_id], "status": r.status})
    return list(out.values())

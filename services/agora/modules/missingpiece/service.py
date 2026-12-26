"""Missing Piece: reverse matching. A blocker is posted; only matched people are asked. Who may be asked: contact.py;
the hourly and daily jobs and the outcome counts: followup.py."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core import events, groups
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.models import User
from agora.core.notify import notify

from . import contact
from .contact import check_text
from .models import MPPing, MPRequest
from .reading import (  # noqa: F401 - the module's read side, called as service.*
    board,
    get_visible,
    groups_api,
    inbox,
    is_open,
    list_mine,
    mine_views,
    open_now,
    paid_available,
    ping_of,
    slot_of,
    view,
)

DEFAULT_BATCH = 5
MAX_OPEN = 10  # open requests per person
CREATE_PER_DAY = 5
REFER_PER_DAY = 5
REFER_TRIES_PER_DAY = 15  # refused ones count here (router.py)
REFER_PER_REQUEST = 3
VOLUNTEER_PER_DAY = 10
INVITE_AGAIN = timedelta(days=14)  # between group invites to one helper, whatever they answered
NOTE_MAX = 600  # what the connect request accepts
OFFERS = {"coauthorship", "paid", "acknowledgement", "skill_swap"}
VISIBILITIES = {"targeted", "board"}
OUTCOMES = {"solved", "partly", "not_solved"}
GONE = "this person can no longer be reached"
CANNOT_ASK = "that person cannot be asked right now"  # one answer for every reason (nothing to learn from it)


def search_people(db: Session, text: str, exclude: set[str], limit: int, viewer_id: str,
                  basis: str = "public") -> list[dict[str, Any]]:
    """matching.api.search_people as `viewer_id`: `why` names only what the viewer may see. `basis="matching"` ranks
    with every field a member lets matching use; only for asks, where the viewer never sees the list."""
    from agora.modules.matching import api as m

    return list(m.search_people(db, text, exclude_user_ids=tuple(exclude), limit=limit, viewer_id=viewer_id, basis=basis))


def is_blocked(db: Session, a: str, b: str) -> bool:
    return bool(contact.mod().is_blocked(db, a, b))


# ---- settings ------------------------------------------------------------------------------
def settings_view(db: Session, user_id: str) -> dict[str, Any]:
    return {"pings_enabled": contact.pings_enabled(db, user_id), "weekly_limit": contact.WEEKLY_PING_CAP,
            "asked_this_week": contact.pings_this_week(db, user_id), "paid_available": paid_available()}


# ---- requests ------------------------------------------------------------------------------
def request_text(req: MPRequest) -> str:
    return " ".join([req.title, req.description, " ".join(req.skills or []), req.field])


def _offers(db: Session, author_id: str, offers: list[str] | None) -> list[str]:
    out = list(dict.fromkeys(offers or []))
    if set(out) - OFFERS:
        raise BadRequest("unknown offer; allowed: " + ", ".join(sorted(OFFERS)))
    if "paid" in out:
        if not paid_available():
            raise BadRequest("paid offers are not available yet")
        author = db.get(User, author_id)
        if author is None or not author.adult_confirmed:
            raise Forbidden("paid offers are for members 18 or older")
    return out


def create_request(db: Session, author_id: str, title: str, description: str = "", skills: list[str] | None = None,
                   field: str = "", offers: list[str] | None = None, visibility: str = "targeted",
                   group_id: str | None = None, batch_size: int = DEFAULT_BATCH) -> MPRequest:
    title = title.strip()
    if not title:
        raise BadRequest("title required")
    if visibility not in VISIBILITIES:
        raise BadRequest("visibility must be targeted or board")
    offers = _offers(db, author_id, offers)
    skills = list(dict.fromkeys(s.strip() for s in (skills or []) if s.strip()))[:20]
    if group_id:
        groups.require_member(db, group_id, author_id)
    check_text(title, description, field, " ".join(skills))
    contact.limit(db, author_id, "create", CREATE_PER_DAY, "new requests")  # also serializes this person's posts
    mine = db.execute(select(MPRequest.title).where(MPRequest.author_id == author_id, open_now())).scalars().all()
    if title.casefold() in {t.casefold() for t in mine}:
        raise Conflict("you already have an open request with this title")
    if len(mine) >= MAX_OPEN:
        raise Conflict(f"you can have {MAX_OPEN} open requests; close one first")
    req = MPRequest(author_id=author_id, group_id=group_id, title=title, description=description.strip(), skills=skills,
                    field=field.strip(), offers=offers, visibility=visibility, batch_size=max(1, min(batch_size, 20)))
    db.add(req)
    db.flush()
    ping_next(db, req)
    return req


def locked_request(db: Session, request_id: str) -> MPRequest:
    """The request, row-locked until commit (Postgres), as it is now: close, answers and widening run one by one."""
    db.flush()
    req = db.get(MPRequest, request_id, with_for_update=True, populate_existing=True)
    if req is None:
        raise NotFound("request not found")
    return req


def _own(db: Session, request_id: str, user_id: str, lock: bool = True) -> MPRequest:
    req = locked_request(db, request_id) if lock else db.get(MPRequest, request_id)
    if req is None or req.author_id != user_id:
        raise NotFound("request not found")  # do not reveal existence
    return req


def ping_next(db: Session, req: MPRequest, now: datetime | None = None, limit: int | None = None) -> list[MPPing]:
    """Ask the next best batch: people the contact rule allows, not asked before, with a free slot this week."""
    now = now or utcnow()
    n = limit or req.batch_size
    about = request_text(req)
    already = set(db.execute(select(MPPing.user_id).where(MPPing.request_id == req.id)).scalars().all())
    exclude = {req.author_id} | already
    hits = search_people(db, about, exclude, n * 6 + 10, req.author_id, basis="matching")
    contact.lock_budgets(db)
    out: list[MPPing] = []
    for hit in hits:
        if len(out) >= n:
            break
        uid = hit["user_id"]
        said = "no" if uid in exclude else contact.verdict(db, req.author_id, uid, about)
        if said == "no" or contact.pings_this_week(db, uid, now, req.author_id) >= contact.WEEKLY_PING_CAP:
            continue
        ping = _ping(db, req, uid, hit.get("why", ""), float(hit.get("score", 0.0)), None, now, said == "ask")
        if ping is not None:
            out.append(ping)
        exclude.add(uid)
    req.waves += 1
    req.last_pinged_at = now
    db.flush()
    return out


def _add_row(db: Session, row: MPPing) -> MPPing | None:
    """None when this person already has a row for the request (a parallel ask or offer)."""
    try:
        with db.begin_nested():
            db.add(row)
            db.flush()
    except IntegrityError:
        return None
    return row


def _ping(db: Session, req: MPRequest, uid: str, why: str, score: float, referred_by: str | None,
          now: datetime, deliver: bool = True) -> MPPing | None:
    ping = _add_row(db, MPPing(request_id=req.id, user_id=uid, why=why, score=score, referred_by=referred_by, created_at=now,
                               source="referral" if referred_by else "match", status="pinged" if deliver else contact.WITHHELD))
    if ping is None or not deliver:
        return ping
    # The notice never carries the problem itself: it may be shown by e-mail or on a lock screen.
    title = "A colleague thinks you could help with a problem" if referred_by else "Someone may need your skills"
    notify(db, uid, "missingpiece.ping", title, "Open it to read what they need. You can help, pass, or suggest someone.",
           {"request_id": req.id, "ping_id": ping.id, "actor_id": req.author_id})
    return ping


# ---- answers -------------------------------------------------------------------------------
def _answerable(db: Session, request_id: str, user_id: str) -> tuple[MPRequest, MPPing | None]:
    """The request as someone who may answer it: asked, or reading it on the board; its author can still be reached."""
    req = locked_request(db, request_id)
    ping = ping_of(db, request_id, user_id)
    if req.author_id == user_id or (ping is None and (req.visibility != "board" or not is_open(req))) \
            or contact.one_shown(db, user_id, req.author_id) is None:
        raise NotFound("request not found")
    if not is_open(req):
        raise Conflict("request is no longer open")
    return req, ping


def respond(db: Session, request_id: str, user_id: str, response: str, note: str = "") -> MPPing:
    if response not in ("help", "decline"):
        raise BadRequest("response must be help or decline")
    req, ping = _answerable(db, request_id, user_id)
    note = note.strip() if response == "help" else ""
    check_text(note)
    if ping is None:
        if response == "decline":
            raise BadRequest("you were not asked about this request")
        if not contact.mod().may_reach(db, user_id, req.author_id):
            raise NotFound("request not found")
        contact.limit(db, user_id, "volunteer", VOLUNTEER_PER_DAY, "offers to help")
        why, ping = "Found your request on the board", slot_of(db, req.id, user_id)
        if ping is not None:  # an ask that never reached them: their own offer takes its place
            ping.why, ping.source, ping.status, ping.score = why, "board", "pinged", 0.0
        else:
            ping = _add_row(db, MPPing(request_id=req.id, user_id=user_id, why=why, source="board"))
        if ping is None:
            raise Conflict("you already answered; reload the page")
    offers_now = response == "help" and ping.status != "helping"
    if response == "decline" and ping.status in ("helping", "withdrawn"):
        ping.status = "withdrawn"  # final: the author was told about the offer once, and is not rung again and again
    elif response == "help" and ping.status == "withdrawn":
        raise Conflict("you withdrew your offer")
    else:
        if ping.responded_at is None or offers_now:
            ping.responded_at = utcnow()
        ping.status = "helping" if response == "help" else "declined"
    ping.note = note
    db.flush()
    if offers_now:  # at most once per person and request
        notify(db, req.author_id, "missingpiece.helper", "Someone offered to help", "Open your request to see who.",
               {"request_id": req.id, "actor_id": user_id})
    return ping


def refer(db: Session, request_id: str, referrer_id: str, target_id: str) -> MPPing:
    """Someone who was asked suggests a person who may know better. The suggested person is asked under the same rules
    as everyone else; the referrer learns only whether it worked."""
    req, ping = _answerable(db, request_id, referrer_id)
    if ping is None:
        raise BadRequest("only people who were asked can suggest someone")
    if target_id in (req.author_id, referrer_id):
        raise BadRequest(CANNOT_ASK)
    contact.limit(db, referrer_id, "refer", REFER_PER_DAY, "suggestions")
    made = db.execute(select(func.count()).select_from(MPPing).where(
        MPPing.request_id == request_id, MPPing.referred_by == referrer_id)).scalar_one()
    if made >= REFER_PER_REQUEST:
        raise Conflict(f"you can suggest {REFER_PER_REQUEST} people for one request")
    contact.lock_budgets(db)
    if (slot_of(db, request_id, target_id) is not None
            or not contact.may_ask(db, req.author_id, target_id, request_text(req))
            or contact.mod().can_request(db, referrer_id, target_id) != (True, "ok")
            or contact.pings_this_week(db, target_id) >= contact.WEEKLY_PING_CAP):
        raise BadRequest(CANNOT_ASK)
    new = _ping(db, req, target_id, "Suggested by someone who was asked first", 0.0, referrer_id, utcnow())
    if new is None:
        raise BadRequest(CANNOT_ASK)
    if ping.status == "pinged":
        ping.status, ping.responded_at = "referred", utcnow()
    db.flush()
    return new


# ---- the author's side ---------------------------------------------------------------------
def helpers(db: Session, request_id: str, author_id: str) -> list[dict]:
    _own(db, request_id, author_id, lock=False)
    rows = db.execute(select(MPPing).where(MPPing.request_id == request_id, MPPing.status == "helping")
                      .order_by(MPPing.score.desc(), MPPing.responded_at)).scalars().all()
    names = contact.shown_to(db, author_id, [r.user_id for r in rows] + [r.referred_by for r in rows])
    from agora.modules.requests import api as req_api

    linked, waiting = set(req_api.connections_of(db, author_id)), req_api.pending_with(db, author_id)
    return [{"user_id": r.user_id, "display_name": names[r.user_id], "note": r.note, "why": r.why, "source": r.source,
             "reply_id": r.id, "referred_by_name": names.get(r.referred_by or ""), "responded_at": r.responded_at,
             "connection": "connected" if r.user_id in linked else "pending" if r.user_id in waiting else "none"}
            for r in rows if r.user_id in names]


def _helper_ping(db: Session, req: MPRequest, helper_id: str) -> MPPing:
    ping = ping_of(db, req.id, helper_id)
    if ping is None or ping.status != "helping":
        raise BadRequest("that person has not offered to help")
    return ping


def _contactable_helper(db: Session, req: MPRequest, helper_id: str) -> MPPing:
    ping = _helper_ping(db, req, helper_id)
    if not contact.mod().may_reach(db, req.author_id, helper_id):
        raise Forbidden(GONE)
    return ping


def connect_data(db: Session, request_id: str, author_id: str, helper_id: str) -> dict:
    """The connect request a client can offer to send. Nothing is sent here."""
    req = _own(db, request_id, author_id, lock=False)
    _contactable_helper(db, req, helper_id)
    return {"to_user_id": helper_id, "context": "missingpiece", "request_id": req.id, "message": connect_note(req)}


def connect_note(req: MPRequest) -> str:
    return f"Thank you for offering to help with \u201c{req.title}\u201d. Can we talk?"[:NOTE_MAX]


def connect(db: Session, request_id: str, author_id: str, helper_id: str, note: str | None = None) -> dict:
    """One tap from "I can help" to a connect request. All of the requests module's own checks and limits apply."""
    req = _own(db, request_id, author_id)
    _contactable_helper(db, req, helper_id)
    from agora.modules.requests import api as req_api

    # A helper who only takes requests from some people did offer to help here: tell them where the request waits
    # (unless they restricted this person).
    _ok, where = contact.mod().can_request(db, author_id, helper_id)
    rid = req_api.create_request(db, author_id, helper_id, (note or "").strip() or connect_note(req))
    if where == "filtered" and author_id not in contact.mod().restricted_ids(db, helper_id):
        notify(db, helper_id, "missingpiece.connect", "The person you offered to help wants to connect",
               "Their request is in your Requests, under filtered.", {"request_id": req.id, "actor_id": author_id})
    return {"connect_request_id": rid, "to_user_id": helper_id}


def invite_to_group(db: Session, request_id: str, author_id: str, helper_id: str, group_id: str) -> dict:
    req = _own(db, request_id, author_id)
    ping = _helper_ping(db, req, helper_id)
    groups.require_group_admin(db, group_id, author_id)
    if not contact.mod().may_reach(db, author_id, helper_id):
        raise Forbidden(GONE)
    if groups.is_member(db, group_id, helper_id):
        raise Conflict("they are already in this group")
    gapi = groups_api()
    gapi.check_newcomer(db, group_id, helper_id, author_id)
    last = ping.group_invited_at
    if last is not None and (last if last.tzinfo else last.replace(tzinfo=UTC)) > utcnow() - INVITE_AGAIN:
        raise Conflict("you already invited them; give them two weeks before you ask again")
    ping.group_invited_at = utcnow()
    gapi.offer_invite(db, group_id, helper_id, author_id)  # an offer to help is not a yes to a group: they accept it (it tells them)
    return {"group_id": group_id, "user_id": helper_id, "status": "invited"}


def close_request(db: Session, request_id: str, author_id: str, helper_id: str | None = None, note: str = "",
                  outcome: str | None = None) -> MPRequest:
    """`outcome`: did it work (solved | partly | not_solved). With a helper the request counts as resolved, unless the
    author says it did not work; only then is the helper credited (`missingpiece.resolved`)."""
    req = _own(db, request_id, author_id)
    if req.status != "open":
        raise Conflict("request already closed")
    if outcome is not None and outcome not in OUTCOMES:
        raise BadRequest("outcome must be one of " + ", ".join(sorted(OUTCOMES)))
    check_text(note)
    if helper_id:
        _helper_ping(db, req, helper_id)
    req.closed_at, req.resolution_note, req.outcome, req.helper_id = utcnow(), note.strip(), outcome, helper_id
    req.status = "resolved" if (helper_id and outcome != "not_solved") or outcome in ("solved", "partly") else "closed"
    db.flush()
    if helper_id and req.status == "resolved":
        events.publish(db, "missingpiece.resolved",
                       {"request_id": req.id, "author_id": req.author_id, "helper_id": helper_id})
        if contact.mod().may_reach(db, author_id, helper_id):
            notify(db, helper_id, "missingpiece.thanks", "Your help made the difference",
                   "Someone you helped marked their request as solved.", {"request_id": req.id, "actor_id": author_id})
    return req

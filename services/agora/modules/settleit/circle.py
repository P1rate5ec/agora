"""Asking somebody one of the two knows to run the test: a connection, or a member of a group they are in.

With private profiles nobody can be found by a search, so this is often the only way to a third person. The rules:
- Each side offers people from their own circle only, and the other side is told that this is what happened.
- The other side's ties to that person are never told to the proposer. They are named only to the other side, who can
  turn the person down, or agree and so say that they know them too.
- Blocks and shared papers still rule a person out. Both sides must agree, and the record says who knew the runner."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.errors import Conflict

from . import common as c
from .models import SIDispute

SHOWN = 30


def knows(db: Session, user_id: str, other_id: str) -> str | None:
    """How the two know each other, or None."""
    from agora.modules.requests import api as req  # core module: a failed check is an error

    if req.are_connected(db, user_id, other_id):
        return "connected"
    if {g.id for g in groups.groups_of(db, user_id)} & {g.id for g in groups.groups_of(db, other_id)}:
        return "group"
    return None


def invited(d: SIDispute) -> bool:
    """The proposed runner came from the circle of one of the two."""
    return bool(d.lab_known_by)


def people(db: Session, d: SIDispute, asker: str, q: str = "") -> list[dict[str, Any]]:
    """Whom `asker` can offer. Nothing here depends on the other side, so nothing about them can be read from it."""
    from agora.modules.profile import api as profile
    from agora.modules.requests import api as req

    from .runner import eligible

    why = {uid: "Your connection" for uid in req.connections_of(db, asker)}
    for g in groups.groups_of(db, asker):
        for uid in groups.member_ids(db, g.id, humans_only=True):
            why.setdefault(uid, f"In {g.name} with you")
    ids = [u for u in why if u not in c.parties(d)]
    names, want = profile.visible_names(db, ids, asker), q.strip().casefold()
    out: list[dict[str, Any]] = []
    for uid in sorted((u for u in ids if want in (names.get(u) or "").casefold() and names.get(u)),
                      key=lambda u: (names[u].casefold(), u)):
        if eligible(db, uid) and not c.blocked(db, uid, asker):
            out.append({"user_id": uid, "display_name": names[uid], "why": why[uid]})
        if len(out) >= SHOWN:
            break
    return out


def refusal(db: Session, lab_id: str, asker: str) -> str | None:
    """Why `asker` cannot offer this person. Speaks only of the asker's own ties; the other side's come up when they
    are asked to agree (`check_approval`)."""
    from .runner import eligible, hard_tie

    if not eligible(db, lab_id):
        return "that person cannot run a test"
    if c.blocked(db, lab_id, asker) or not knows(db, asker, lab_id):
        return "you can only ask your own connections and members of your groups this way"
    tie = hard_tie(db, lab_id, asker, "you")
    return f"conflict of interest: {tie}" if tie else None


def check_approval(db: Session, d: SIDispute, user_id: str, said_so: bool) -> None:
    """The other side agrees to somebody the proposer knows. A tie of their own has to be said first."""
    from .runner import hard_tie

    if not invited(d) or c.slot(d, user_id) in d.lab_known_by:
        return
    if hard_tie(db, d.lab_user_id or "", user_id, "you"):
        raise Conflict("that person could not be confirmed as independent from you; choose someone else")
    if knows(db, user_id, d.lab_user_id or ""):
        if not said_so:
            raise Conflict("you know this person too: agree again and say so, and the other side will see it")
        d.lab_known_by = sorted({*d.lab_known_by, c.slot(d, user_id)})

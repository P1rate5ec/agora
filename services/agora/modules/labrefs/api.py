"""Functions other modules may call. See README.md."""
from __future__ import annotations

from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import cleanup, orcid, service
from .conversations import member_left as _member_left  # "_" = not gated: export, deletion
from .models import Affiliation, Barred, Inquiry, Invite, Lab, Message, Thread

PERIODIC_JOBS = [("labrefs.tick", cleanup.tick, 3600)]


def flag_enabled() -> bool:
    return service.flag_enabled()


def orcid_provider() -> str:
    """"real" | "fake": where employment records come from (orcid.py)."""
    return orcid.provider_mode()


def verified_labs_of(db: Session, user_id: str) -> list[dict[str, Any]]:
    """The user's own verified lab affiliations (for the user themselves only; never show to others)."""
    return [a for a in service.my_affiliations(db, user_id) if a["verified"]]


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    """Own claims, inquiries, asks and conversations. Only the user's OWN words; nothing about the other person."""
    threads = db.execute(select(Thread).where((Thread.candidate_id == user_id) | (Thread.member_id == user_id))).scalars().all()
    out_threads = []
    for t in threads:
        candidate = t.candidate_id == user_id
        if candidate and not t.released:
            continue  # not passed on yet: the asker does not know about it
        msgs = db.execute(select(Message).where(Message.thread_id == t.id, Message.author_pid == (t.candidate_pid if candidate else t.member_pid))
                          .order_by(Message.created_at)).scalars()
        out_threads.append({"id": t.id, "role": "candidate" if candidate else "member", "status": t.status if candidate or t.closing_at is None else "closed",
                            "my_name": (t.candidate_persona if candidate else t.member_persona).get("pen_name", ""),
                            "answers": None if candidate else t.answers,
                            "my_messages": [{"body": m.body, "created_at": m.created_at.isoformat()} for m in msgs]})
    return {
        "labs_added": [{"id": lab.id, "name": lab.name} for lab in db.execute(select(Lab).where(Lab.created_by == user_id)).scalars()],
        "affiliations": service.my_affiliations(db, user_id),  # unguarded (off)
        "inquiries": [{"id": i.id, "lab_id": i.lab_id, "status": i.status, "my_name": i.alias, "created_at": i.created_at.isoformat()}
                      for i in db.execute(select(Inquiry).where(Inquiry.candidate_id == user_id)).scalars()],
        "invites": [{"id": v.id, "status": v.status}
                    for v in db.execute(select(Invite).where(Invite.member_id == user_id)).scalars()],
        "threads": out_threads,
    }


def delete_user_data(db: Session, user_id: str) -> None:
    for t in db.execute(select(Thread).where(Thread.member_id == user_id)).scalars().all():
        _member_left(db, t, take_back=True)
    mine = select(Inquiry.id).where(Inquiry.candidate_id == user_id)
    threads = list(db.execute(select(Thread.id).where((Thread.candidate_id == user_id) | Thread.inquiry_id.in_(mine))).scalars())
    db.execute(delete(Message).where(Message.thread_id.in_(threads)))
    db.execute(delete(Thread).where(Thread.id.in_(threads)))
    db.execute(delete(Invite).where(Invite.inquiry_id.in_(mine) | (Invite.member_id == user_id)))
    db.execute(delete(Inquiry).where(Inquiry.candidate_id == user_id))
    db.execute(delete(Affiliation).where(Affiliation.user_id == user_id))
    db.execute(delete(Barred).where(Barred.user_id == user_id))
    for lab in db.execute(select(Lab).where(Lab.created_by == user_id)).scalars():  # others use the page
        lab.created_by = ""
    db.flush()

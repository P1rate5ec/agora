from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_human, require_member_human
from agora.core.db import get_db
from agora.core.errors import BadRequest, NotFound
from agora.core.savedroute import SavedRoute
from agora.fieldlimits import CODE, ID, LINE, Name
from agora.modules.staffaudit import api as staffaudit
from agora.modules.staffaudit.api import staff_human

from . import access, deliveries, dm, registry, views
from . import service as svc
from .models import Bot

router = APIRouter(prefix="/bots", tags=["bots"], route_class=SavedRoute)  # saves before it answers


class BotIn(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    webhook_url: str = Field(max_length=500)
    description: str = Field(default="", max_length=500)
    commands: list[Name] = Field(default_factory=list, max_length=20)
    is_public: bool = False


class BotPatch(BaseModel):
    """Only the fields that are sent change."""

    webhook_url: str | None = Field(default=None, max_length=500)
    description: str | None = Field(default=None, max_length=500)
    commands: list[Name] | None = Field(default=None, max_length=20)
    is_public: bool | None = None
    status: str | None = Field(None, max_length=CODE)


class RotateIn(BaseModel):
    overlap_hours: int = Field(default=registry.OVERLAP_HOURS, ge=0, le=72)


class InstallIn(BaseModel):
    bot_id: str | None = Field(None, max_length=ID)
    builtin_key: str | None = Field(None, max_length=ID)
    config: dict[str, Any] = Field(default_factory=dict, max_length=20)


class ConfigIn(BaseModel):
    config: dict[str, Any] = Field(max_length=20)


class SharingIn(BaseModel):
    allow: bool


class ReviewIn(BaseModel):
    decision: Literal["approved", "rejected"]
    note: str = Field(default="", max_length=LINE)


class SuspendIn(BaseModel):
    reason: str = Field(min_length=3, max_length=LINE)


@router.get("/directory")
def directory(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    return svc.directory(db)


@router.post("", status_code=201)
def register(body: BotIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)):
    bot, secret = svc.register_bot(db, p.user_id, body.name, body.webhook_url, body.description, body.commands, body.is_public)
    return views.owned_view(db, bot, with_secret=secret)


@router.get("/mine")
def mine(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    return [views.owned_view(db, b) for b in svc.my_bots(db, p.user_id)]


@router.get("/dms")
def my_dms(p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    return dm.my_bot_dms(db, p.user_id)


# ---- staff (every decision goes into the staff access log)
def _decided(db: Session, p: Principal, action: str, bot: Bot, reason: str = "") -> dict[str, Any]:
    staffaudit.record(db, p, f"bots.{action}", [bot.owner_user_id], ("bot", bot.id), reason)
    return views.staff_view(db, bot)


@router.get("/review")
def review_queue(p: Principal = Depends(staff_human), db: Session = Depends(get_db)):
    return [views.staff_view(db, b) for b in registry.review_list(db)]


@router.post("/{bot_id}/review")
def review(bot_id: str, body: ReviewIn, p: Principal = Depends(staff_human), db: Session = Depends(get_db)):
    return _decided(db, p, "review", registry.review(db, bot_id, body.decision, body.note, p.user_id), body.note)


@router.post("/{bot_id}/suspend")
def suspend(bot_id: str, body: SuspendIn, p: Principal = Depends(staff_human), db: Session = Depends(get_db)):
    return _decided(db, p, "suspend", registry.suspend(db, bot_id, body.reason, p.user_id), body.reason)


@router.post("/{bot_id}/unsuspend")
def unsuspend(bot_id: str, p: Principal = Depends(staff_human), db: Session = Depends(get_db)):
    return _decided(db, p, "unsuspend", registry.unsuspend(db, bot_id, p.user_id))


# ---- in groups
@router.get("/groups/{group_id}")
def group_bots(group_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    return svc.list_for(db, group_id, p.user_id)


@router.post("/groups/{group_id}", status_code=201)
def install_bot(group_id: str, body: InstallIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    if not (body.bot_id or body.builtin_key):
        raise BadRequest("choose a bot")
    inst = svc.install(db, group_id, p.user_id, body.bot_id, body.builtin_key, body.config)
    return {"install_id": inst.id, "bot_id": inst.bot_id, "config": inst.config, "bot": _installed(db, inst, p.user_id)}


@router.patch("/groups/{group_id}/{bot_id}")
def configure_bot(group_id: str, bot_id: str, body: ConfigIn, p: Principal = Depends(require_human),
                  db: Session = Depends(get_db)):
    return _installed(db, svc.configure(db, group_id, p.user_id, bot_id, body.config), p.user_id)


@router.delete("/groups/{group_id}/{bot_id}")
def uninstall_bot(group_id: str, bot_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    svc.uninstall(db, group_id, p.user_id, bot_id)
    return {"status": "removed"}


@router.post("/groups/{group_id}/{bot_id}/sharing")
def share_my_messages(group_id: str, bot_id: str, body: SharingIn, p: Principal = Depends(require_member_human),
                      db: Session = Depends(get_db)):
    """My own choice: may this bot get the ordinary messages I write in this group?"""
    return _installed(db, svc.set_sharing(db, group_id, p.user_id, bot_id, body.allow), p.user_id)


def _installed(db: Session, inst: Any, viewer_id: str) -> dict[str, Any]:
    bot = db.get(Bot, inst.bot_id)
    assert bot is not None
    return views.installed_view(db, inst, bot, viewer_id)


# ---- one bot
@router.get("/{bot_id}")
def one_bot(bot_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    bot = db.get(Bot, bot_id)
    if bot is not None and bot.owner_user_id == p.user_id and bot.status != "deleted":
        return views.owned_view(db, bot)
    if bot is None or not access.can_use(db, p.user_id, bot):
        raise NotFound("bot not found")
    return views.bot_view(bot)


@router.post("/{bot_id}/dm")
def open_dm(bot_id: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)):
    """Open (or return) a direct-message conversation between me and this bot, through Agora's bridge bot."""
    return dm.open_bot_dm(db, p.user_id, bot_id)


@router.patch("/{bot_id}")
def update(bot_id: str, body: BotPatch, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    bot = svc.owned_bot(db, bot_id, p.user_id)
    removed = svc.update_bot(db, bot, body.model_dump(exclude_unset=True))
    return {**views.owned_view(db, bot), "removed_from_groups": removed}


@router.post("/{bot_id}/rotate-secret")
def rotate(bot_id: str, body: RotateIn | None = None, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    bot = svc.owned_bot(db, bot_id, p.user_id)
    secret = svc.rotate_secret(db, bot, (body or RotateIn()).overlap_hours)
    return {"webhook_secret": secret, "old_secret_valid_until": views.owned_view(db, bot)["old_secret_valid_until"]}


@router.delete("/{bot_id}")
def delete(bot_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    return {"status": "deleted", "removed_from_groups": svc.delete_bot(db, svc.owned_bot(db, bot_id, p.user_id))}


@router.post("/{bot_id}/test", status_code=202)
def test_delivery(bot_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    """Send a signed test request to the bot's server. Read the result from the delivery list."""
    return svc.send_test(db, svc.owned_bot(db, bot_id, p.user_id))


@router.get("/{bot_id}/deliveries")
def delivery_log(bot_id: str, limit: int = Query(50, ge=1, le=200), p: Principal = Depends(require_human),
                 db: Session = Depends(get_db)):
    return deliveries.log_of(db, svc.owned_bot(db, bot_id, p.user_id), limit)


@router.get("/{bot_id}/deliveries/{delivery_id}")
def delivery(bot_id: str, delivery_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    return deliveries.one(db, svc.owned_bot(db, bot_id, p.user_id), delivery_id)

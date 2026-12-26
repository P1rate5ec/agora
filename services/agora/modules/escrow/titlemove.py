"""Registered work named on a Deal Card: a deal never changes who owns it unless both signed that it does.

`card.licence.ipregistry_record_ids` names the work a deal is about. By default that is a licence only. A deal moves
ownership only when the signed card carries `licence.transfer_share_bps`: the part of each named title (1 to 10000, of
the whole title) that goes from the seller to the buyer once the seller was paid in full. It is part of the signed terms
digest, and the seller must hold that share when they sign. A deal paid by a group cannot carry it: the registry knows
people as owners, and the share would land on whichever admin pressed the button.
"""
from __future__ import annotations

import inspect
import logging
import os
from typing import Any

from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict

from .base import record, tell
from .models import EscrowDeal

log = logging.getLogger("agora.escrow")


def _registry() -> Any | None:
    """ipregistry.api while Titles are switched on, else None."""
    if os.environ.get("AGORA_FLAG_IP_TITLES", "0") != "1":
        return None
    try:
        from agora.core import release
        from agora.modules.ipregistry import api as ipregistry
    except ImportError:
        return None
    return ipregistry if release.is_running("ipregistry") else None


def available() -> bool:
    return _registry() is not None


def clean_share(raw: Any, record_ids: list[str]) -> int | None:
    """The signed share, or None: no transfer (also for 0, an empty value or a deal that names no work)."""
    if raw in (None, "", 0) or raw is False:
        return None
    if isinstance(raw, bool) or not isinstance(raw, int) or not 1 <= raw <= 10_000:
        raise BadRequest("the share that changes hands must be between 0.01% and 100%")
    if not record_ids:
        raise BadRequest("name the registered work whose ownership changes hands")
    return raw


def agreed_share(deal: EscrowDeal) -> int | None:
    return _licence(deal).get("transfer_share_bps")


def _licence(deal: EscrowDeal) -> dict[str, Any]:
    return ((deal.meta or {}).get("card") or {}).get("licence") or {}


def require_possible(deal: EscrowDeal) -> None:
    """When terms are written."""
    if agreed_share(deal) is None:
        return
    if not available():
        raise BadRequest("ownership of registered work cannot change hands through a deal on this server")
    if deal.buyer_group_id:
        raise BadRequest("a group cannot own registered work; for a change of ownership a person has to be the buyer")


def require_held(db: Session, deal: EscrowDeal) -> None:
    """When the seller signs: they hold the share they promise, and nobody disputes the title."""
    share = agreed_share(deal)
    if share is None:
        return
    for rid in _licence(deal).get("ipregistry_record_ids") or []:
        registry = _registry()
        title = registry.get_title(db, rid, deal.seller_id) if registry else None
        if title is None:
            raise Conflict("one of the works named for the change of ownership is not a title you can transfer")
        if title.get("status") == "disputed":
            raise Conflict("ownership of a named work is disputed; settle that first")
        if _share_of(title, deal.seller_id) < share:
            raise Conflict("you do not own the share of the named work that these terms promise")


def _share_of(title: dict[str, Any], user_id: str) -> int:
    return sum(int(o.get("share_bps") or 0) for o in title.get("owners") or [] if o.get("user_id") == user_id)


def on_paid(db: Session, deal: EscrowDeal) -> None:
    """The seller was paid in full. Registry trouble never blocks the money: the change stays for the two people."""
    lic, share, registry = _licence(deal), agreed_share(deal), _registry()
    ids = lic.get("ipregistry_record_ids") or []
    if not ids or (registry is None and share is None):
        return
    waiting = []
    for rid in ids:
        try:
            with db.begin_nested():
                if registry is None:
                    raise LookupError("titles are switched off")
                if not _apply(db, registry, deal, rid, share):
                    continue
                if share is not None:
                    record(db, deal, None, "title_transferred", None, idem_key=f"title:{rid}"[:128], item_id=rid,
                           share_bps=share)
        except Exception as exc:  # noqa: BLE001 - registry trouble must not touch the money transition
            log.warning("ipregistry entry skipped for deal %s: %s", deal.id, type(exc).__name__)
            waiting.append(rid)
    if waiting and share is not None:
        record(db, deal, None, "title_transfer_waiting", None, item_ids=waiting, share_bps=share)
        tell(db, deal, ("buyer", "seller"), "escrow_title_waiting",
             "The agreed change of ownership is not recorded yet: record it together in the registry")


def _apply(db: Session, registry: Any, deal: EscrowDeal, rid: str, share: int | None) -> bool:
    """One named work. False: nothing to record (a title in a deal that only licenses it)."""
    title = registry.get_title(db, rid)
    if share is None and title is not None:
        return False
    extra: dict[str, Any] = {}
    if share is not None:
        if title is None:
            raise ValueError("only a title can change hands")
        if "share_bps" in inspect.signature(registry.record_transfer).parameters:
            extra["share_bps"] = share
        elif _share_of(title, deal.seller_id) != share:  # it would move everything the seller holds
            raise ValueError("this registry cannot move a part of a share")
    terms = registry.active_terms(db, rid)
    registry.record_transfer(db, rid, deal.seller_id, deal.buyer_id, deal.id, (terms or {}).get("id"), **extra)
    return True

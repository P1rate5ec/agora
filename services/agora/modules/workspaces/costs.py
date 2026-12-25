"""Who should pay what: one payer, equal split, custom shares or by usage. A suggestion shown to the group; the server
itself is always charged to the group wallet, never to a member."""
from __future__ import annotations

from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.errors import BadRequest
from agora.core.notify import notify

from . import billing, states
from .models import Workspace

MAX_WEIGHT = 1_000_000


def split_exact(total: int, weights: dict[str, int]) -> dict[str, int]:
    """Split `total` by integer weights, summing exactly (largest remainder, ties by id)."""
    w = {k: v for k, v in weights.items() if v > 0}
    wsum = sum(w.values())
    if total < 0 or wsum == 0:
        raise BadRequest("nothing to split")
    base = {k: total * v // wsum for k, v in w.items()}
    rest = total - sum(base.values())
    for k in sorted(w, key=lambda k: (-(total * w[k] % wsum), k))[:rest]:
        base[k] += 1
    return base


def check_split(db: Session, group_id: str, split: dict) -> dict:
    mode = split.get("mode", "equal")
    current = set(states.members(db, group_id))
    if mode in ("equal", "usage"):  # usage: follow the latest usage report; equal until one exists
        return {"mode": mode}
    if mode == "one_payer":
        if split.get("payer_id") not in current:
            raise BadRequest("payer must be a member")
        return {"mode": "one_payer", "payer_id": split["payer_id"]}
    if mode == "custom":
        raw = split.get("shares")
        if not isinstance(raw, dict) or any(isinstance(v, bool) or not isinstance(v, int) for v in raw.values()):
            raise BadRequest("custom shares must be whole numbers per member")
        shares = {str(k): v for k, v in raw.items()}
        if any(v < 0 or v > MAX_WEIGHT for v in shares.values()) or sum(shares.values()) == 0:
            raise BadRequest("custom shares need positive weights")
        if not set(shares) <= current:
            raise BadRequest("shares may only name members")
        return {"mode": "custom", "shares": shares}
    raise BadRequest("mode must be equal, one_payer, custom or usage")


def set_split(db: Session, ws: Workspace, actor_id: str, split: dict) -> dict:
    groups.require_group_admin(db, ws.group_id, actor_id)
    ws.billing_split = check_split(db, ws.group_id, split)
    states.audit(db, ws, "billing_split_changed", actor_id, {"mode": ws.billing_split["mode"]})
    named = ws.billing_split.get("shares") or {ws.billing_split.get("payer_id"): 1}
    for uid, weight in named.items():
        if uid and weight and uid != actor_id:
            notify(db, uid, "workspaces.share_changed", "Your share of the workspace costs changed",
                   "A group admin changed who pays what. It is a suggestion: nothing is taken from you.",
                   {"workspace_id": ws.id, "group_id": ws.group_id})
    db.flush()
    return ws.billing_split


def member_shares(db: Session, ws: Workspace) -> dict[str, int]:
    """Suggested monthly contribution per current member (minor units); sums exactly to the monthly price."""
    current = states.members(db, ws.group_id)
    if not current:
        return {}
    split = ws.billing_split or {}
    weights: dict[str, int] = {}
    if split.get("mode") == "one_payer":
        weights = {str(split.get("payer_id")): 1}
    elif split.get("mode") == "custom":
        weights = dict(split.get("shares") or {})
    elif split.get("mode") == "usage":
        from .fairshare import latest_usage

        weights = latest_usage(db, ws)[1]
    weights = {k: v for k, v in weights.items() if v > 0 and k in current}  # nobody pays for a group they left
    return split_exact(ws.monthly_price_minor, weights or dict.fromkeys(current, 1))


def drop_member(db: Session, ws: Workspace, user_id: str) -> bool:
    """A member left: take them out of the split. True when their part has to be covered by the others now."""
    split = dict(ws.billing_split or {})
    if split.get("mode") == "one_payer" and split.get("payer_id") == user_id:
        ws.billing_split = {"mode": "equal"}
        return True
    if split.get("mode") == "custom" and user_id in (split.get("shares") or {}):
        shares = {k: v for k, v in split["shares"].items() if k != user_id}
        ws.billing_split = {"mode": "custom", "shares": shares} if sum(shares.values()) else {"mode": "equal"}
        return True
    return False


def costs_view(db: Session, ws: Workspace) -> dict:
    paid = states.aware(ws.paid_until)
    return {"currency": ws.currency, "monthly_price_minor": ws.monthly_price_minor,
            "shares": member_shares(db, ws), "wallet_id": ws.wallet_id,
            "balance_minor": billing.balance(db, ws) if ws.provider != "own_server" else 0,
            "split": ws.billing_split or {"mode": "equal"}, "next_charge_at": paid.isoformat() if paid else None}

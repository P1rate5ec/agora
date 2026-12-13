"""Notification kinds of switched-off modules (release registry, launch guarantee A).

A module that is `off` must not reach members, not even through a notification: its kinds are not stored or pushed
when they arrive (an off module's account-lifecycle handlers still run, and may call notify), and items stored while
it was on are left out of the list, the unread count and the e-mail digest until it is switched on again. Nothing is
deleted (the member's export still has them)."""
from __future__ import annotations

from typing import Any

from sqlalchemy import not_, or_

# Kinds whose prefix is not the module's own name.
ALIASES = {"assist.": "assists", "escrow_": "escrow", "club_session_": "paperrooms"}


def _off_prefixes() -> list[str]:
    from agora.core import release

    st = release.state()
    out = [f"{n}." for n, m in st.modules.items() if not m.running]
    out += [p for p, m in ALIASES.items() if st.channel(m) == "off"]
    return out


def kind_hidden(kind: str) -> bool:
    return any((kind or "").startswith(p) for p in _off_prefixes())


def visible_clause(column: Any) -> Any:
    """SQL condition: the kind belongs to no switched-off module (True when every module is running)."""
    prefixes = _off_prefixes()
    if not prefixes:
        return column.is_not(None) | column.is_(None)
    return not_(or_(*[column.like(p.replace("_", "\\_") + "%", escape="\\") for p in prefixes]))

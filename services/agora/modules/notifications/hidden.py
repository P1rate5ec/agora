"""Notification kinds of switched-off modules (release registry, launch guarantee A).

A module that is `off` must not reach members, not even through a notification: its kinds are not stored or pushed
when they arrive (an off module's account-lifecycle handlers still run, and may call notify), and items stored while
it was on are left out of the list, the unread count and the e-mail digest until it is switched on again. Nothing is
deleted (the member's export still has them)."""
from __future__ import annotations

from typing import Any

from sqlalchemy import not_, or_

# A kind belongs to module `m` when it is `m` itself or starts with `m.`. Kinds named otherwise are listed here, by
# exact kind and by prefix (a test scans the source so that a new kind cannot be left without an owner).
KIND_ALIASES = {
    "group.ai_policy": "agents", "chat_safety": "bridge", "system.test": "notifications",
    "connect_request": "requests", "request_accepted": "requests", "interview_rating_due": "requests",
    "group_interview": "requests", "group_interview_decision": "requests",
    "group_invite": "groups", "group_join_approved": "groups", "group_join_request": "groups",
    "group_link_joined": "groups",
}
PREFIX_ALIASES = {"assist.": "assists", "escrow_": "escrow", "club_session_": "paperrooms"}
ALIASES = PREFIX_ALIASES  # older name
NEVER_HIDDEN_PREFIX = "security."  # notices about the member's own account security reach them whatever is off


def _modules() -> dict[str, Any]:
    from agora.core import release

    return release.state().modules


def owner(kind: str, modules: Any = None) -> str | None:
    """The module a notification kind belongs to, or None (unknown kind, or a security notice)."""
    kind = kind or ""
    if kind.startswith(NEVER_HIDDEN_PREFIX):
        return None
    if kind in KIND_ALIASES:
        return KIND_ALIASES[kind]
    names = modules if modules is not None else _modules()
    head = kind.split(".", 1)[0]
    if head in names:
        return head
    return next((m for p, m in PREFIX_ALIASES.items() if kind.startswith(p)), None)


def _off() -> set[str]:
    from agora.core import release

    st = release.state()
    off = {n for n, m in st.modules.items() if not m.running}
    off |= {m for m in set(KIND_ALIASES.values()) | set(PREFIX_ALIASES.values()) if st.channel(m) == "off"}
    return off


def kind_hidden(kind: str) -> bool:
    off = _off()
    return bool(off) and owner(kind) in off


def visible_clause(column: Any) -> Any:
    """SQL condition: the kind belongs to no switched-off module (True when every module is running). Same rule as
    `owner`: the module name exactly or followed by a dot, the exact and prefix aliases; security notices always."""
    off = _off()
    conds: list[Any] = []
    for name in sorted(off):
        conds.append(column == name)
        conds.append(column.like(_esc(name + ".") + "%", escape="\\"))
    conds += [column.like(_esc(p) + "%", escape="\\") for p, m in PREFIX_ALIASES.items() if m in off]
    exact_off = [k for k, m in KIND_ALIASES.items() if m in off]
    if exact_off:
        conds.append(column.in_(exact_off))
    if not conds:
        return column.is_not(None) | column.is_(None)
    exact_on = [k for k, m in KIND_ALIASES.items() if m not in off]  # an alias wins over a name-shaped prefix
    keep = [column.like(_esc(NEVER_HIDDEN_PREFIX) + "%", escape="\\")] + ([column.in_(exact_on)] if exact_on else [])
    return or_(not_(or_(*conds)), *keep)


def module_clause(column: Any, module: str) -> Any:
    """SQL condition: the kind belongs to `module` (same rule as `owner`)."""
    mine = [column == module, column.like(_esc(module + ".") + "%", escape="\\"),
            *(column.like(_esc(p) + "%", escape="\\") for p, m in PREFIX_ALIASES.items() if m == module),
            column.in_([k for k, m in KIND_ALIASES.items() if m == module])]
    others = [k for k, m in KIND_ALIASES.items() if m != module]
    return or_(*mine) & column.not_in(others) & not_(column.like(_esc(NEVER_HIDDEN_PREFIX) + "%", escape="\\"))


def _esc(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")

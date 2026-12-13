"""Which module a group belongs to, by its `kind` (release registry, launch guarantee A).

Some features make groups of their own (paper rooms, AI rooms, team rooms, co-op councils, data conversations). Those
rows live in the core `groups` table with the feature's `kind`. While the owning module is `off` its groups are not
listed anywhere a member looks for groups (my groups, Explore, search, the Chats screen) and are not opened by id; when
the module is switched on again they come back as they were. Nothing is deleted or changed.

Every `kind` passed to `core.groups.create_group` in the code base must appear here or be a plain study group
(tests/groups/test_off_module_groups.py scans the source)."""
from __future__ import annotations

from agora.core.models import Group

# kind -> owning module. "study" (the default) belongs to this module, which is core.
KIND_MODULE: dict[str, str] = {
    "study": "groups",
    "interview": "requests",
    "discuss": "feed",
    "ai_room": "agents",
    "paper_room": "paperrooms",
    "team": "missingpiece",
    "coop": "coopmodel",
    "datafinder_conversation": "datafinder",
}


def owner_module(kind: str | None) -> str:
    return KIND_MODULE.get(kind or "study", "groups")


def off_kinds() -> set[str]:
    """Group kinds whose owning module is switched off now (read on every call, like the registry)."""
    from agora.core import release

    return {k for k, m in KIND_MODULE.items() if not release.is_running(m)}


def shown(group: Group | None, hidden: set[str] | None = None) -> bool:
    """False for a group whose owning module is off. `hidden` = a precomputed `off_kinds()` (lists)."""
    if group is None:
        return False
    return (group.kind or "study") not in (off_kinds() if hidden is None else hidden)

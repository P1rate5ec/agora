"""What the group decides by vote, when governance is there: upload rules and ending the workspace."""
from __future__ import annotations

from types import ModuleType


def governance() -> ModuleType | None:
    """The governance API with this module's actions registered, or None (then group admins decide)."""
    try:
        from agora.modules.governance import api as gov
    except ImportError:
        return None
    register_actions(gov)
    return gov


def register_actions(gov: ModuleType) -> None:
    from .ending import ACTION_END, on_end_vote
    from .rules import ACTION_SET_RULES, on_rules_vote

    gov.register_action(ACTION_SET_RULES, on_rules_vote)
    gov.register_action(ACTION_END, on_end_vote)

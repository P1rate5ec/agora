from __future__ import annotations

from agora.core import groups as core

from .base import BuiltinBot, Ctx, Private, clip, names_for

NOT_NOW = Private("Suggestions are not available right now. Please try again later.")


class MatcherBot(BuiltinBot):
    """Answers only the member who asked, in a direct message, and only with what that member may see anyway: public
    profile fields, people they may see, never someone blocked either way."""

    key, name, handle = "matcher", "Matcher", "matcher"
    description = "Suggests people who could join your group: /match [what you need]. The answer comes to you alone."
    commands = ("match",)
    after_commit = True
    help = (("/match", "Suggests people who fit this group"), ("/match Bayesian statistics", "Suggests people for that need"))
    sees = ("The /match messages people send it", "The group's name, description and member list")
    does = ("Answers in a direct message that only the person who asked can read",)

    def handle_command(self, command: str, ctx: Ctx) -> str | Private | None:
        db = ctx.db
        group = core.get_group(db, ctx.group_id)
        query = ctx.args.strip() or f"{group.name}. {group.description}"
        from agora.modules.moderation.api import blocked_ids  # always present: never optional

        try:
            from agora.modules.matching.api import search_people

            exclude = {*core.member_ids(db, ctx.group_id), ctx.user_id, *blocked_ids(db, ctx.user_id)}
            hits = search_people(db, query[:500], exclude_user_ids=tuple(exclude), limit=5, viewer_id=ctx.user_id,
                                 basis="public")
            names = names_for(db, [h["user_id"] for h in hits], ctx.user_id)
        except Exception:  # noqa: BLE001 - switched off or failing
            return NOT_NOW
        hits = [h for h in hits if h["user_id"] in names]
        if not hits:
            return Private(f"No suggestions for {group.name} yet. Describe what you need, for example "
                           "`/match Bayesian statistics` in the group.")
        lines = [f"- {names[h['user_id']] or 'A member'}: {clip(str(h.get('why', '')), 160)}" for h in hits]
        return Private(f"People who could fit {group.name}:\n" + "\n".join(lines)
                       + "\nA group admin can invite them from the group's page.")

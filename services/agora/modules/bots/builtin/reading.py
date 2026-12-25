"""Reading-group scheduler: propose slots that are sociable in every member's timezone, poll, confirm, remind."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from agora.core import groups as core
from agora.core import meetings

from ..models import BotInstall
from ..schema import topic_field
from .base import BuiltinBot, Ctx, clip, set_state

USAGE = "Usage: /readinggroup propose <paper or topic> | vote <n> | status | confirm | cancel"


MEETING_KIND = "readinggroup"


def _meeting_access(db: Session, install_id: str, viewer_id: str) -> meetings.MeetingAccess | None:
    """Members of the install's group, once a session is confirmed; the proposer and group admins moderate."""
    inst = db.get(BotInstall, install_id)
    poll = (inst.state or {}).get("poll") or {} if inst is not None else {}
    if inst is None or not inst.group_id or poll.get("status") != "confirmed":
        return None
    m = core.membership(db, inst.group_id, viewer_id)
    if m is None:
        return None
    moderator = m.role == "admin" or poll.get("proposer") == viewer_id
    return meetings.MeetingAccess(room=meetings.room_for_ref(MEETING_KIND, inst.id), moderator=moderator)


meetings.register_resolver(MEETING_KIND, _meeting_access)


def member_zones(db: Session, group_id: str) -> dict[str, ZoneInfo | None]:
    """Each member's time zone where their profile shows it publicly, else None: the times proposed in the group must
    not give away a time zone someone hides."""
    zones: dict[str, ZoneInfo | None] = {}
    for uid in core.member_ids(db, group_id, humans_only=True):
        try:
            from agora.modules.profile.api import visible_profile

            tz = (visible_profile(db, uid, None) or {}).get("timezone")
            zones[uid] = ZoneInfo(tz) if tz else None
        except Exception:  # noqa: BLE001 - profiles unavailable, or a zone name that does not exist
            zones[uid] = None
    return zones


def propose_slots(zones: dict[str, ZoneInfo | None], now: datetime, n: int = 3) -> list[datetime]:
    """Best UTC hours over the next 7 days: most members between 08:00 and 21:00 local, then closest to 'evening'."""
    start = (now + timedelta(days=1)).replace(minute=0, second=0, microsecond=0)
    scored = []
    for day in range(7):
        for hour in range(24):
            t = start.replace(hour=hour) + timedelta(days=day)
            ok = 0
            known = [z for z in zones.values() if z] or [ZoneInfo("UTC")]
            for z in known:
                ok += 8 <= t.astimezone(z).hour < 21
            mid = sum(abs(t.astimezone(z).hour - 18) for z in known)
            scored.append((-ok, mid, t))
    scored.sort()
    picked: list[datetime] = []
    for _, _, t in scored:
        if all(t.date() != p.date() for p in picked):
            picked.append(t)
        if len(picked) == n:
            break
    return sorted(picked)


def _fmt(t: datetime) -> str:
    return t.strftime("%a %d %b %H:%M UTC")


def _poll_text(poll: dict) -> str:
    votes = poll["votes"]
    lines = [f"Reading group: {poll['topic']}"]
    for i, iso in enumerate(poll["options"], 1):
        lines.append(f"{i}. {_fmt(datetime.fromisoformat(iso))} ({sum(1 for v in votes.values() if v == i - 1)} votes)")
    if poll.get("unknown"):
        lines.append("Times are in UTC. Some members do not show a time zone, so check that these suit you.")
    lines.append("Vote with `/readinggroup vote <n>`; an admin or the proposer confirms with `/readinggroup confirm`.")
    return "\n".join(lines)


def _when(poll: dict) -> datetime:
    t = datetime.fromisoformat(poll["when"])
    return t if t.tzinfo else t.replace(tzinfo=UTC)


class ReadingGroupBot(BuiltinBot):
    key, name, handle = "reading_group", "Reading group scheduler", "readinggroup"
    description = "Finds meeting times across timezones, runs a poll, confirms and reminds."
    commands = ("readinggroup", "rg")
    interval_seconds = 300
    settings = (topic_field(),)
    help = (("/rg propose Attention is all you need", "Proposes three times and starts a vote"),
            ("/rg vote 2", "Votes for a time"), ("/rg confirm", "Picks the time with the most votes"),
            ("/rg status", "Shows the vote or the next session"), ("/rg cancel", "Cancels the vote or the session"))
    sees = ("The /readinggroup and /rg messages people send it", "Time zones members show publicly on their profiles")
    does = ("Posts the vote, the confirmed time with a video link, and a reminder in the group's chat",)

    def handle_command(self, command: str, ctx: Ctx) -> str | None:
        parts = ctx.args.strip().split(None, 1)
        sub, arg = (parts[0].lower() if parts else "status"), (parts[1].strip() if len(parts) > 1 else "")
        poll = (ctx.install.state or {}).get("poll")
        if poll and poll.get("status") == "confirmed" and _when(poll) + timedelta(hours=3) < ctx.now:
            poll = None  # that session is over
        if sub == "propose":
            return self._propose(ctx, poll, arg)
        if not poll or poll.get("status") not in ("open", "confirmed"):
            return "No reading group is planned yet. " + USAGE
        if sub == "status":
            return _poll_text(poll) if poll["status"] == "open" else f"Confirmed: {poll['topic']} on {_fmt(_when(poll))}. {poll['link']}"
        if sub == "cancel":
            if not self._may_decide(ctx, poll):
                return "Only the proposer or a group admin can do that."
            set_state(ctx.install, poll={**poll, "status": "cancelled"})
            return "Poll cancelled." if poll["status"] == "open" else f"Session cancelled: {poll['topic']}."
        if sub not in ("vote", "confirm"):
            return USAGE
        if poll["status"] != "open":
            return f"Already confirmed for {_fmt(_when(poll))}."
        return self._vote(ctx, poll, arg) if sub == "vote" else self._confirm(ctx, poll)

    @staticmethod
    def _may_decide(ctx: Ctx, poll: dict) -> bool:
        return ctx.is_admin() or ctx.user_id == poll["proposer"]

    @staticmethod
    def _propose(ctx: Ctx, poll: dict | None, arg: str) -> str:
        if not arg:
            return USAGE
        if poll and poll.get("status") == "open":
            return "A poll is already open. Confirm or cancel it first."
        if poll and poll.get("status") == "confirmed":
            return f"A session is already set for {_fmt(_when(poll))}. Cancel it first with `/rg cancel`."
        zones = member_zones(ctx.db, ctx.group_id)
        slots = propose_slots(zones, ctx.now)
        poll = {"topic": clip(arg, 150), "options": [t.isoformat() for t in slots], "votes": {}, "status": "open",
                "proposer": ctx.user_id, "unknown": any(z is None for z in zones.values())}
        set_state(ctx.install, poll=poll)
        return _poll_text(poll)

    @staticmethod
    def _vote(ctx: Ctx, poll: dict, arg: str) -> str:
        n = int(arg) if arg.isdecimal() and len(arg) < 4 else 0
        if not 1 <= n <= len(poll["options"]):
            return f"Vote with a number from 1 to {len(poll['options'])}."
        poll = {**poll, "votes": {**poll["votes"], ctx.user_id: n - 1}}
        set_state(ctx.install, poll=poll)
        return _poll_text(poll)

    def _confirm(self, ctx: Ctx, poll: dict) -> str:
        if not self._may_decide(ctx, poll):
            return "Only the proposer or a group admin can do that."
        ahead = [i for i, iso in enumerate(poll["options"]) if datetime.fromisoformat(iso) > ctx.now]
        if not ahead:
            return "All proposed times have passed. Cancel with `/rg cancel` and propose again."
        tally = {i: sum(1 for v in poll["votes"].values() if v == i) for i in ahead}
        when = poll["options"][max(ahead, key=lambda i: (tally[i], -i))]
        link = meetings.agora_link(MEETING_KIND, ctx.install.id)  # no token in chat: signed per viewer when opened
        set_state(ctx.install, poll={**poll, "status": "confirmed", "when": when, "link": link, "reminded": False})
        return f"Confirmed: {poll['topic']} on {_fmt(datetime.fromisoformat(when))}. Video: {link}"

    def tick_install(self, db: Session, inst: BotInstall, now: datetime) -> str | None:
        poll = (inst.state or {}).get("poll") or {}
        if poll.get("status") != "confirmed" or poll.get("reminded"):
            return None
        when = _when(poll)
        if timedelta(0) <= when - now <= timedelta(hours=1):
            set_state(inst, poll={**poll, "reminded": True})
            return f"Reminder: reading group \"{poll['topic']}\" starts at {_fmt(when)}. {poll['link']}"
        return None

"""Why the suggestion list is empty, and what the member can do about it (`GET /matching/empty-state`). Always on.

"You are all caught up" was shown to somebody whose profile said nothing, and to the third member of a new server. This says
which it is. The texts come from here, so web and phone say the same thing.

What it never gives away:
- how many members there are or work in a field: only "not many" and "fewer than five" (which nobody at all is too). Only
  the member's own skips and saves are counted;
- that somebody blocked the member: people left out by a block, a hold or the rule for younger members are not mentioned,
  and the member and field counts are taken over everyone in good standing, without looking at blocks, so they do not
  change when one is made."""
from __future__ import annotations

from urllib.parse import quote

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from agora.core.models import User

from . import deps, newfit, parts
from .emptytexts import FACTS as FACT_TEXTS
from .emptytexts import LANGS, PARTS, REASONS, STEPS, counted
from .models import Fingerprint, Saved

FEW_MEMBERS = 20  # up to here "not many members" is the honest reason, whatever the member did with them
FEW_IN_FIELD = 5
LOOK_AT = 200  # accounts checked at most to decide "at least FEW_*"

# Where each part is filled in, for the web app (the phone goes by `key`).
PART_PATHS = {"fields": "/profile/edit?section=research", "topics": "/profile/edit?section=research",
              "methods": "/profile/edit?section=research", "bio": "/profile/edit?section=basics",
              "open_questions": "/profile/edit?section=questions", "works": "/settings/papers"}


def _at_least(db: Session, ids: list[str], n: int) -> bool:
    from . import service

    return len(service._active_humans(db, ids[:LOOK_AT])) >= n


def _others(user_id: str) -> Select[tuple[str, list]]:
    return (select(Fingerprint.user_id, Fingerprint.fields).join(User, User.id == Fingerprint.user_id)
            .where(Fingerprint.user_id != user_id, Fingerprint.vector.is_not(None), User.status == "active",
                   User.is_agent.is_(False)))


def _few_members(db: Session, user_id: str) -> bool:
    ids = [uid for uid, _ in db.execute(_others(user_id).limit(LOOK_AT))]
    return not _at_least(db, ids, FEW_MEMBERS)


def _few_in_field(db: Session, user_id: str, fields: set[str]) -> bool:
    return not _at_least(db, [uid for uid, f in db.execute(_others(user_id)) if fields & set(f or ())], FEW_IN_FIELD)


def _questions_on() -> bool:
    from agora.core import release

    return release.is_running("questions")


def describe(db: Session, user_id: str, lang: str = "en") -> dict:
    from . import service
    from .fingerprint import get_fingerprint, refresh

    lang = lang if lang in LANGS else "en"
    fp = get_fingerprint(db, user_id) or refresh(db, user_id)
    own = deps.get_profile(db, user_id) or {}
    missing = [p for p in parts.PARTS if p not in parts.filled(own, fp.n_works if fp is not None else 0)]
    skipped = len(service.skipped_ids(db, user_id))
    saved = int(db.scalar(select(func.count()).select_from(Saved).where(Saved.user_id == user_id)) or 0)
    matchable = fp is not None and bool(fp.vector)
    facts: list[dict] = []

    if deps.hidden_from_matching(db, user_id):
        reason = "profile_hidden"
    elif not matchable:
        reason = "profile_thin"
    elif service.ranked(db, user_id, limit=1).order:
        reason = "more_people"
    else:
        handled = skipped or saved or deps.connected_or_pending(db, user_id) or deps.pending_with(db, user_id)
        reason = "few_members" if _few_members(db, user_id) else "all_seen" if handled else "no_fit"
        assert fp is not None
        if fp.fields and _few_in_field(db, user_id, set(fp.fields)):
            facts.append({"kind": "field_few", "text": FACT_TEXTS[lang]["field_few"]})
        if skipped:
            facts.append({"kind": "skipped", "count": skipped,
                          "text": counted(lang, "skipped", skipped, days=service.skip_days())})
        if saved:
            facts.append({"kind": "saved", "count": saved, "text": counted(lang, "saved", saved)})
        if fp.goals or fp.languages:  # said to everyone who listed any: it does not tell whether somebody was left out
            facts.append({"kind": "filters", "text": FACT_TEXTS[lang]["filters"]})
    if newfit.wanted(db, user_id) and reason not in ("profile_hidden", "profile_thin"):
        facts.append({"kind": "notice_on", "text": FACT_TEXTS[lang]["notice_on"]})

    title, text = REASONS[lang][reason]
    return {"reason": reason, "title": title, "text": text, "facts": facts,
            "steps": _steps(db, user_id, lang, reason, missing, skipped, [str(f) for f in own.get("fields") or []]),
            "new_fit": newfit.view(db, user_id)}


def _steps(db: Session, user_id: str, lang: str, reason: str, missing: list[str], skipped: int,
           fields: list[str]) -> list[dict]:
    """What to do next, the most useful first. `path` is a page of the web app; a step without one is an action."""
    texts = STEPS[lang]

    def step(kind: str, path: str | None = None, text: str | None = None, **more: object) -> dict:
        label, hint = texts[text or kind]
        return {"kind": kind, "label": label, "hint": hint, "path": path, **more}

    if reason == "more_people":
        return [step("show_more")]
    out: list[dict] = []
    if reason == "profile_hidden":
        out.append(step("open_profile", "/settings/privacy"))
    if missing:
        s = step("complete_profile", PART_PATHS[missing[0]],
                 parts=[{"key": p, "label": PARTS[lang][p], "path": PART_PATHS[p]} for p in missing])
        out.append({**s, "hint": s["hint"].format(parts=", ".join(PARTS[lang][p] for p in missing))})
    if reason not in ("profile_hidden", "profile_thin"):  # these help only once there is something to match on
        if skipped:
            out.append(step("undo_skips", count=skipped))
        if newfit.enabled() and not newfit.wanted(db, user_id):
            out.append(step("new_fit_notice"))
    if _questions_on():
        out.append(step("communities", "/questions/communities"))
        if fields:
            s = step("questions", f"/questions?field={quote(fields[0])}", text="questions.field", field=fields[0])
            out.append({**s, "label": s["label"].format(field=fields[0])})
        else:
            out.append(step("questions", "/questions"))
    return [*out, step("check_again")]

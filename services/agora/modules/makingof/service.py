"""Story lifecycle: draft (timeline -> narrative), edit, approve or decline, publish to the feed or keep private,
take down again. Every change to the words clears the approvals, and approvals name the exact version they saw."""
from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import events, groups, sideeffects
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.models import User
from agora.core.notify import notify

from . import drafting, people, timeline
from .models import MakingofOptIn, MakingofStory

MAX_CLAIMS = 200
MAX_POSTS = 40
EDITABLE = ("draft", "approved")
RETRACT = "makingof.delete_status"
Commit = Callable[[], None] | None


def version(st: MakingofStory) -> str:
    blob = json.dumps([st.title, st.claims], sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


def get(db: Session, story_id: str, user_id: str, *, lock: bool = False, member: bool = False) -> MakingofStory:
    """A story is seen by the group's members and by the people whose approval it needs (who may have left).
    `member=True` for actions only current members take."""
    q = select(MakingofStory).where(MakingofStory.id == story_id)
    if lock:
        q = q.with_for_update().execution_options(populate_existing=True)
    st = db.scalar(q)
    inside = st is not None and groups.is_member(db, st.group_id, user_id)
    if st is None or not (inside or user_id in (st.required_approvers or [])):
        raise NotFound("story not found")
    if member and not inside:
        raise Forbidden("only current members of the group can do that")
    return st


def _tell(db: Session, st: MakingofStory, user_ids: set[str], kind: str, title: str) -> None:
    for uid in sorted(u for u in user_ids if u):
        notify(db, uid, kind, title, "", {"story_id": st.id})


def _limit(db: Session, user_id: str, commit: Commit) -> None:
    from agora.modules.moderation import api as mod_api

    if not mod_api.allow_action(db, user_id, "makingof.draft", 10, 86400):
        raise Conflict("too many drafts today; try again tomorrow")
    if commit:
        commit()  # nothing is held open while the model writes


def _manuscript_title(db: Session, group_id: str, manuscript_id: str | None) -> str:
    if not manuscript_id:
        return ""
    from agora.modules.publishing import api as pub

    facts = pub.manuscript_facts(db, manuscript_id)
    if not facts or facts["group_id"] != group_id:
        raise NotFound("paper not found in this group")
    return str(facts.get("title") or "")[:300]


def _draft(db: Session, group_id: str, user_id: str, manuscript_id: str | None, subject_id: str | None) -> dict:
    items, status = timeline.collect(db, group_id, user_id, manuscript_id, subject_id)
    owners = {i["owner_id"] for i in items if i["owner_id"]}
    gone = owners - people.reachable(db, owners)  # a deleted or banned account cannot approve: its items stay out
    items = [i for i in items if i["owner_id"] not in gone]
    for n, i in enumerate(items, 1):
        i["ref"] = f"T{n}"
    if not items:
        raise BadRequest("nothing to tell yet: no evidence found for this group")
    out = drafting.draft(db, group_id, user_id, items)
    missing = sorted(k for k, v in status.items() if v.startswith("failed"))
    return {**out, "items": items, "meta": {"ai_note": out["ai_note"], "missing": missing}}


def _apply(db: Session, st: MakingofStory, user_id: str, d: dict) -> None:
    st.timeline, st.claims, st.rejected_claims = d["items"], d["claims"], d["rejected"]
    st.draft_source, st.meta = d["source"], d["meta"]
    st.required_approvers = people.approvers(db, st.group_id, st.manuscript_id, st.title, d["claims"], d["items"],
                                             {user_id}, every_item=True)
    st.approvals, st.declined, st.status, st.status_ids = [], [], "draft", []
    db.flush()
    _tell(db, st, set(st.required_approvers) - {user_id}, "makingof.approval", "A story that includes you needs your approval")


def create(db: Session, user_id: str, group_id: str, manuscript_id: str | None = None, subject_id: str | None = None,
           commit: Commit = None) -> MakingofStory:
    groups.require_member(db, group_id, user_id)
    title = _manuscript_title(db, group_id, manuscript_id)
    _limit(db, user_id, commit)
    d = _draft(db, group_id, user_id, manuscript_id, subject_id)
    group = groups.get_group(db, group_id)
    st = MakingofStory(group_id=group_id, manuscript_id=manuscript_id, subject_id=subject_id, created_by=user_id,
                       title=f"The making of {title}" if title else f"How our work in {group.name} came about"[:300])
    db.add(st)
    db.flush()
    _apply(db, st, user_id, d)
    return st


def redraft(db: Session, story_id: str, user_id: str, commit: Commit = None) -> MakingofStory:
    st = get(db, story_id, user_id, member=True)
    if st.status not in EDITABLE:
        raise Conflict(f"story is {st.status}")
    seen = version(st)
    _limit(db, user_id, commit)
    d = _draft(db, st.group_id, user_id, st.manuscript_id, st.subject_id)
    st = get(db, story_id, user_id, lock=True, member=True)
    if st.status not in EDITABLE or version(st) != seen:
        raise Conflict("the story changed while it was being redrafted; look at it again")
    _apply(db, st, user_id, d)
    return st


def _check_words(texts: list[str]) -> None:
    from agora.modules.moderation import api as mod_api

    if any(t and not mod_api.check_text(t)[0] for t in texts):
        raise BadRequest("a line was not accepted by the content filter; please rephrase")


def edit(db: Session, story_id: str, user_id: str, claims: list[dict[str, Any]], title: str | None = None,
         seen: str | None = None) -> MakingofStory:
    st = get(db, story_id, user_id, lock=True, member=True)
    if st.status not in EDITABLE:
        raise Conflict(f"story is {st.status}")
    if seen and seen != version(st):
        raise Conflict("someone else changed the story meanwhile. Copy your words, press Cancel and edit the new version")
    known = {i["id"] for i in st.timeline}
    by_ref = {i["ref"]: i["id"] for i in st.timeline}  # display refs (T3) are accepted too
    clean = []
    for c in claims[:MAX_CLAIMS]:
        text = " ".join(str(c.get("text", "")).split())[:1000]
        raw = c.get("refs") if isinstance(c.get("refs"), list) else []
        refs = [x for x in (by_ref.get(r, r) for r in raw if isinstance(r, str)) if x in known]
        if not text:
            continue
        if not refs:
            raise BadRequest("every line must cite at least one timeline item")
        clean.append({"text": text, "refs": list(dict.fromkeys(refs))})
    if not clean:
        raise BadRequest("a story needs at least one line")
    new_title = " ".join((title or "").split())[:300] or st.title
    _check_words([new_title, *(c["text"] for c in clean)])
    st.claims, st.title = clean, new_title
    st.required_approvers = people.approvers(db, st.group_id, st.manuscript_id, st.title, clean, st.timeline,
                                             {user_id}, every_item=False)
    st.approvals, st.declined, st.status = [], [], "draft"
    db.flush()
    _tell(db, st, set(st.required_approvers) - {user_id}, "makingof.approval", "A story that includes you was changed: please look again")
    return st


def _approver(db: Session, story_id: str, user_id: str) -> MakingofStory:
    st = get(db, story_id, user_id, lock=True)
    if st.status not in EDITABLE:
        raise Conflict(f"story is {st.status}")
    if user_id not in st.required_approvers:
        raise Forbidden("only authors and people named in the story approve it")
    return st


def approve(db: Session, story_id: str, user_id: str, seen: str) -> MakingofStory:
    st = _approver(db, story_id, user_id)
    if seen != version(st):
        raise Conflict("the story changed since you read it; look at it again before approving")
    was = st.status
    st.approvals = sorted(set(st.approvals) | {user_id})
    st.declined = [d for d in st.declined or [] if d["user_id"] != user_id]
    if set(st.required_approvers) <= set(st.approvals):
        st.status = "approved"
    db.flush()
    if st.status == "approved" and was != "approved":
        _tell(db, st, {st.created_by} - {user_id}, "makingof.ready", "Everyone approved your story: you can publish it")
    return st


def decline(db: Session, story_id: str, user_id: str, note: str = "") -> MakingofStory:
    """Say no, or take back an approval. The story cannot be published until this person approves."""
    st = _approver(db, story_id, user_id)
    note = " ".join(note.split())[:300]
    _check_words([note])
    st.approvals = [a for a in st.approvals if a != user_id]
    st.declined = [*(d for d in st.declined or [] if d["user_id"] != user_id), {"user_id": user_id, "note": note}]
    st.status = "draft"
    db.flush()
    _tell(db, st, {st.created_by} - {user_id}, "makingof.declined", "Someone did not approve your story")
    return st


def keep_private(db: Session, story_id: str, user_id: str) -> MakingofStory:
    st = get(db, story_id, user_id, lock=True, member=True)
    if st.status == "published":
        raise Conflict("already published")
    st.status, st.approvals = "private", []
    db.flush()
    return st


def reopen(db: Session, story_id: str, user_id: str) -> MakingofStory:
    st = get(db, story_id, user_id, lock=True, member=True)
    if st.status not in ("private", "retracted"):
        raise Conflict(f"story is {st.status}")
    st.status, st.approvals, st.declined, st.status_ids = "draft", [], [], []
    db.flush()
    return st


def delete_story(db: Session, story_id: str, user_id: str) -> None:
    st = get(db, story_id, user_id, lock=True, member=True)
    if st.status == "published":
        raise Conflict("take the story down from the feed first")
    if st.created_by != user_id and groups.require_member(db, st.group_id, user_id).role != "admin":
        raise Forbidden("only whoever started the story or a group admin can delete it")
    db.delete(st)
    db.flush()


def notice(st: MakingofStory) -> str:
    how = "Drafted with AI" if st.draft_source == "llm" else "Put together"
    return f"{how} from our group's own record. Everyone named approved this text."


def story_text(st: MakingofStory) -> str:
    when = {i["id"]: i["at"][:10] for i in st.timeline}
    lines = []
    for c in st.claims:
        days = sorted({when.get(r, "?") for r in c["refs"]} - {"?"})
        new = [d for d in days if d not in c["text"]]  # a plain dated line already says its day
        lines.append(f"- {c['text']}" + (f" [{', '.join(new)}]" if new else ""))
    return "\n".join([st.title, *lines, notice(st)])


def chunks(text: str, size: int = 450) -> list[str]:
    out, cur = [], ""
    for line in text.split("\n"):
        while len(line) > size:
            if cur:
                out.append(cur)
                cur = ""
            out.append(line[:size])
            line = line[size:]
        if len(cur) + len(line) + 1 > size and cur:
            out.append(cur)
            cur = ""
        cur = f"{cur}\n{line}" if cur else line
    if cur:
        out.append(cur)
    return out


def _still_allowed(db: Session, st: MakingofStory) -> bool:
    """Everyone needed still exists, and every private item cited still has its owner's opt-in."""
    needed = set(st.required_approvers)
    if needed - people.reachable(db, needed) or not needed <= set(st.approvals):
        return False
    cited = {r for c in st.claims for r in c["refs"]}
    for i in st.timeline:
        if i["private"] and i["id"] in cited:
            kind, item_id = i["id"].split(":", 1)
            if db.scalar(select(MakingofOptIn.id).where(
                    MakingofOptIn.group_id == st.group_id, MakingofOptIn.owner_id == i["owner_id"],
                    MakingofOptIn.item_kind == ("deadend" if kind == "dead" else kind),
                    MakingofOptIn.item_id == item_id)) is None:
                return False
            if not groups.is_member(db, st.group_id, i["owner_id"]):
                return False
    return True


def publish(db: Session, story_id: str, user_id: str, seen: str) -> MakingofStory:
    st = get(db, story_id, user_id, lock=True, member=True)
    if st.status != "approved":
        raise Conflict("every author and named person must approve first" if st.status == "draft" else f"story is {st.status}")
    if user_id not in st.required_approvers:
        raise Forbidden("only authors and people named in the story publish it")
    if seen != version(st):
        raise Conflict("the story changed since you read it; look at it again")
    if not _still_allowed(db, st):
        raise Conflict("someone in this story left or withdrew their evidence; edit or redraft it, then approve again")
    _check_words([st.title, *(c["text"] for c in st.claims)])
    from agora.core.bridge import get_social_bridge

    u = db.get(User, user_id)
    if u is None or not u.mastodon_account_id:
        raise BadRequest("no feed account for this user")
    parts = chunks(story_text(st))
    if len(parts) > MAX_POSTS:
        raise BadRequest("the story is too long to publish; shorten it")
    ids: list[str] = []
    try:
        for chunk in parts:
            ids.append(get_social_bridge().post_status(u.mastodon_account_id, chunk, "public", ids[-1] if ids else None))
    except Exception as exc:  # never leave half a story on the feed
        _remove_posts(db, st.id, u.mastodon_account_id, ids)
        db.commit()  # the retry of a failed removal must survive this error
        raise HTTPException(503, "The feed did not accept the post, so nothing was published. Try again later.") from exc
    st.status, st.status_ids, st.published_by = "published", ids, user_id
    events.publish(db, "makingof.published", {"story_id": st.id, "group_id": st.group_id})
    _tell(db, st, set(st.required_approvers) - {user_id}, "makingof.published", "A story that includes you was published")
    db.flush()
    return st


def _remove_posts(db: Session, story_id: str, account_id: str | None, ids: list[str]) -> None:
    """Delete from the feed now; whatever the feed refuses is retried by the worker."""
    from agora.core.bridge import get_social_bridge

    for status_id in reversed(ids):
        try:
            get_social_bridge().delete_status(status_id, account_id)
        except Exception:  # noqa: BLE001
            sideeffects.enqueue(db, RETRACT, {"status_id": status_id, "account_id": account_id},
                                key=f"{RETRACT}:{status_id}")


@sideeffects.handler(RETRACT)
def _retry_remove(db: Session, payload: dict) -> None:
    from agora.core.bridge import get_social_bridge

    get_social_bridge().delete_status(payload["status_id"], payload.get("account_id"))


def retract(db: Session, st: MakingofStory) -> None:
    author = db.get(User, st.published_by) if st.published_by else None
    _remove_posts(db, st.id, author.mastodon_account_id if author else None, list(st.status_ids or []))
    st.status, st.status_ids, st.approvals = "retracted", [], []
    db.flush()


def unpublish(db: Session, story_id: str, user_id: str) -> MakingofStory:
    """Anyone who had to approve (or a group admin) can take a published story down again."""
    st = get(db, story_id, user_id, lock=True)
    if st.status != "published":
        raise Conflict(f"story is {st.status}")
    m = groups.membership(db, st.group_id, user_id)
    if user_id not in st.required_approvers and not (m and m.role == "admin"):
        raise Forbidden("only people named in the story or a group admin can take it down")
    retract(db, st)
    _tell(db, st, set(st.required_approvers) - {user_id}, "makingof.retracted", "A story that includes you was taken down")
    return st

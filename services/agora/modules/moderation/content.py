"""One list of everything members write that others can see, so that all of it can be reported, read by staff, taken
down and put back in the same way.

Each module describes its own tables in `agora/modules/<module>/reportable.py`:

    from agora.modules.moderation.api import Surface
    SURFACES = [Surface("comment", "Survey comment", SurveyComment, text=("text",), author="author_id")]
    NOT_SHOWN = {"surveys_prefs": "the member's own choices"}
    WAITING = [Waiting("Ads to review", Survey, lambda: [Survey.status == "in_review"])]  # other staff work, if any

- A report names `kind="content"` and `target_id="<module>:<key>:<row id>"`. Who wrote it is read from the row, never
  taken from the reporter. Older target ids of the features' own report buttons are understood through `aliases`.
- Taking down: `hide` when the module can hide a row itself (it keeps the text), else the text is replaced by MARK and
  an encrypted copy is kept for RESTORE_DAYS so that a successful appeal can put it back (`moderation_removed`).
- `anonymous`: the author's account is used for the decision but not shown to staff.
`tests/moderation/test_reportable.py` fails when a table with free text is neither a surface nor in NOT_SHOWN.
"""
from __future__ import annotations

import importlib
import importlib.util
import json
import logging
import pkgutil
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from agora.core import release
from agora.core.crypto import open_secret, seal_secret
from agora.core.errors import BadRequest, NotFound
from agora.core.ids import utcnow

from .models import Appeal, ModAction, Removed, Report

log = logging.getLogger("agora.moderation.content")

KIND = "content"
MARK = "[Removed by a moderator]"
RESTORE_DAYS = 30
_ADDRESS = ("url", "link", "website", "uri")
# The report kinds that existed before `content`, and the surface each one is about.
BUILT_IN = {"question": ("questions:question",), "question_post": ("questions:post",), "group": ("groups:group",),
            "user": ("profile:profile",), "profile": ("profile:profile",), "agent": ("agents:agent", "byoagent:agent")}

Author = str | Callable[[Session, Any], str | None]


@dataclass(frozen=True)
class Surface:
    key: str
    label: str  # what a member would call it: "Survey comment"
    model: Any
    text: tuple[str, ...]  # columns staff read and that are cleared
    author: Author = "created_by"
    by: str = "id"  # column the report's row id is looked up in
    aliases: tuple[str, ...] = ()  # older target ids: "<alias>:<row id>"
    anonymous: bool | Callable[[Any], bool] = False
    read: Callable[[Session, Any], dict[str, Any]] | None = None  # name -> text, when `text` is encrypted or elsewhere
    # Columns to clear; default: `text`, apart from dictionaries (name those). "column.key": only the texts under that key.
    wipe: tuple[str, ...] | None = None
    stays: dict[str, str] = field(default_factory=dict)  # columns of `text` that a removal leaves, and why
    blank: str = ""  # what stands there after a removal instead of MARK
    hide: Callable[[Session, Any, str], None] | None = None  # (db, row, reason): the module's own way, keeps the text
    keep: tuple[str, ...] = ()  # columns `hide` changes: put back as they were
    unhide: Callable[[Session, Any], None] | None = None  # when putting `keep` back is not enough
    final: bool = False  # `hide` cannot be undone; the author has to add it again
    fixed: str = ""  # part of a signed or legal record: why it cannot be taken down (staff act on the account)
    settle: Callable[[Session, Any], None] | None = None  # staff decided it stays: end the module's own hold
    after: Callable[[Session, Any], None] | None = None  # once cleared or put back (mirrors, search indexes)
    other: dict[str, str] = field(default_factory=dict)  # columns with text that need no report, and why
    # Shown only inside something else: (its surface, this table's column with that row's id[, that row's column when it is
    # not the reported id]), or a condition made from that row. A report on the whole shows staff its parts (parts.py).
    within: tuple[str, str | Callable[[Any], Any]] | tuple[str, str, str] | None = None
    module: str = ""

    @property
    def ref(self) -> str:
        return f"{self.module}:{self.key}"

    def is_anonymous(self, row: Any) -> bool:
        return bool(self.anonymous(row)) if callable(self.anonymous) else self.anonymous

    def author_of(self, db: Session, row: Any) -> str | None:
        value = self.author(db, row) if callable(self.author) else getattr(row, self.author)
        return str(value) if value else None


# ---- the list
@lru_cache(maxsize=1)
def _load() -> tuple[dict[str, Surface], dict[str, Surface], dict[str, dict[str, str]], dict[str, list[Any]]]:
    from dataclasses import replace

    import agora.modules as package

    by_ref: dict[str, Surface] = {}
    by_alias: dict[str, Surface] = {}
    not_shown: dict[str, dict[str, str]] = {}
    waiting: dict[str, list[Any]] = {}
    for info in pkgutil.iter_modules(package.__path__):
        name = f"agora.modules.{info.name}.reportable"
        if importlib.util.find_spec(name) is None:
            continue
        mod = importlib.import_module(name)
        not_shown[info.name] = dict(getattr(mod, "NOT_SHOWN", {}))
        waiting[info.name] = list(getattr(mod, "WAITING", []))
        for raw in getattr(mod, "SURFACES", []):
            s = replace(raw, module=info.name)
            if s.within is not None and ":" not in s.within[0]:
                s = replace(s, within=(f"{info.name}:{s.within[0]}", *s.within[1:]))
            if s.ref in by_ref:
                raise ValueError(f"{s.ref} is listed twice")
            by_ref[s.ref] = s
            for alias in s.aliases:
                if alias in by_alias:
                    raise ValueError(f"the alias {alias} is listed twice")
                by_alias[alias] = s
    return by_ref, by_alias, not_shown, waiting


def surfaces() -> dict[str, Surface]:
    """"<module>:<key>" -> Surface, for every module, whatever its release channel."""
    return _load()[0]


def not_shown() -> dict[str, dict[str, str]]:
    return _load()[2]


def waiting_lists() -> dict[str, list[Any]]:
    """module -> its WAITING (desk.py)."""
    return _load()[3]


def _row(db: Session, s: Surface, row_id: str) -> Any | None:
    if s.by == "id":
        return db.get(s.model, row_id)
    return db.scalars(select(s.model).where(getattr(s.model, s.by) == row_id).limit(1)).first()


def find(db: Session, kind: str, target_id: str) -> tuple[Surface, Any | None] | None:
    """The surface a report is about and its row (None when it is gone). None: no surface (chat, feed, unknown)."""
    refs, aliases, *_ = _load()
    if kind in BUILT_IN:
        found = None
        for ref in BUILT_IN[kind]:
            if (s := refs.get(ref)) is not None:
                row = _row(db, s, target_id)
                if row is not None:
                    return s, row
                found = found or (s, None)
        return found
    if kind not in (KIND, "other"):
        return None
    head, _, row_id = target_id.rpartition(":")
    s = refs.get(head) or aliases.get(head)
    return (s, _row(db, s, row_id)) if s is not None and row_id else None


def bind(db: Session, kind: str, target_id: str) -> str | None:
    """The author of reported content. NotFound when it does not exist or its feature is off: the answer is the same."""
    found = find(db, kind, target_id)
    if found is None:
        if kind == KIND:
            raise NotFound("not found")
        return None
    s, row = found
    if row is None or (kind == KIND and not release.is_running(s.module)):
        if kind == KIND:
            raise NotFound("not found")
        return None
    return s.author_of(db, row)


def label(kind: str, target_id: str) -> str:
    """What the reported thing is, in a member's words."""
    names = {"chat_message": "Chat message", "feed_status": "Post", "user": "Member", "profile": "Profile",
             "group": "Group", "agent": "AI agent", "question": "Question", "question_post": "Answer or reply"}
    if kind in names:
        return names[kind]
    refs, aliases, *_ = _load()
    head = target_id.rpartition(":")[0]
    s = refs.get(head) or aliases.get(head)
    return s.label if s is not None else "Something else"


# ---- reading
def _flat(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return "; ".join(f"{k}: {t}" for k, v in value.items() if (t := _flat(v)))
    if isinstance(value, (list, tuple)):
        return ", ".join(t for v in value if (t := _flat(v)))
    return str(value)


def words(db: Session, s: Surface, row: Any) -> list[dict[str, str]]:
    """[{name, text}] of what others can read in it."""
    raw = s.read(db, row) if s.read is not None else {c: getattr(row, c) for c in s.text}
    return [{"name": name.strip("_").replace("_", " "), "text": text[:20000]} for name, value in raw.items() if (text := _flat(value).strip())]


def view(db: Session, rep: Report) -> dict[str, Any]:
    """What staff see when they open a report: {label, state: shown|removed|gone|elsewhere, text, author_id,
    author_hidden, written_at}. The caller logs the reading."""
    from . import evidence

    out: dict[str, Any] = {"label": label(rep.target_kind, rep.target_id), "state": "elsewhere", "text": [], "author_id": rep.target_user_id,
                           "author_hidden": False, "written_at": None}
    found = find(db, rep.target_kind, rep.target_id)
    if found is None:
        if rep.target_kind not in ("chat_message", "feed_status"):
            return out
        try:
            item = evidence.read_item(db, rep.target_kind, rep.target_id)
        except evidence.Unreachable:
            return {**out, "state": "unreachable"}
        if item["state"] == evidence.GONE:
            return {**out, "state": "gone"}
        if item["state"] != evidence.KEPT:
            return out
        return {**out, "state": "shown", "text": [{"name": "text", "text": item.get("text") or ""}],
                "written_at": item.get("written_at"), "pictures": int(item.get("attachments") or 0)}
    s, row = found
    if row is None:
        return {**out, "state": "gone"}
    hidden = s.is_anonymous(row)
    return {**out, "state": "removed" if _held(db, rep) else "shown", "text": words(db, s, row), "author_hidden": hidden,
            "author_id": None if hidden else s.author_of(db, row), "written_at": getattr(row, "created_at", None)}


def hides_author(db: Session, rep: Report) -> bool:
    found = find(db, rep.target_kind, rep.target_id)
    return bool(found and found[1] is not None and found[0].is_anonymous(found[1]))


# ---- taking down and putting back
def _cleared(s: Surface, attr: str, value: Any) -> Any:
    if isinstance(value, list):
        return []
    if isinstance(value, dict):  # same shape, so screens that expect its keys still work
        return {k: _cleared(s, attr, v) if isinstance(v, (str, list, dict)) else v for k, v in value.items()}
    if not isinstance(value, str) or not value:
        return value
    if any(attr.endswith(a) or attr.startswith(a) for a in _ADDRESS):
        return ""
    column = s.model.__mapper__.column_attrs.get(attr)  # None: a key inside a dictionary
    size = getattr(column.columns[0].type, "length", None) if column is not None else None
    return (s.blank or MARK)[:size]


def _cleared_under(s: Surface, attr: str, key: str, value: Any) -> Any:
    """The same value, with only what stands under `key` cleared, at any depth."""
    if isinstance(value, dict):
        return {k: _cleared(s, key, v) if k == key else _cleared_under(s, attr, key, v) for k, v in value.items()}
    return [_cleared_under(s, attr, key, v) for v in value] if isinstance(value, list) else value


def _after_removal(s: Surface, attr: str, value: Any) -> Any:
    """What the column holds once the content is taken down."""
    names = s.wipe if s.wipe is not None else s.text
    if attr in names:
        return value if isinstance(value, dict) and s.wipe is None else _cleared(s, attr, value)
    for name in names:
        column, _, key = name.partition(".")
        if column == attr and key:
            value = _cleared_under(s, attr, key, value)
    return value


def _held(db: Session, rep: Report) -> Removed | None:
    return _removal(db, rep.target_kind, rep.target_id)


def _removal(db: Session, kind: str, target_id: str) -> Removed | None:
    return db.scalars(select(Removed).where(Removed.target_kind == kind, Removed.target_id == target_id,
                                            Removed.restored_at.is_(None)).order_by(Removed.created_at.desc()).limit(1)).first()


def is_removed(db: Session, kind: str, target_id: str) -> bool:
    return _removal(db, kind, target_id) is not None


def take_down(db: Session, rep: Report, reason: str = "") -> bool:
    """Remove the reported content for everyone. False when the engine does it (chat, feed: bridge/handlers.py).
    BadRequest when this kind of report has nothing to remove, so that nobody is told that it was removed."""
    if rep.target_kind in ("chat_message", "feed_status"):
        return False
    found = find(db, rep.target_kind, rep.target_id)
    if found is None:
        raise BadRequest("nothing can be removed from here for this report; warn the member, or open the feature's own queue")
    s, row = found
    if row is None:
        raise NotFound("this content no longer exists; dismiss the report, or warn the member")
    if _held(db, rep) is not None:
        return True
    if s.fixed:
        raise BadRequest(s.fixed)
    kept: dict[str, Any] = {}
    if s.hide is not None:
        kept = {c: getattr(row, c) for c in s.keep}
        s.hide(db, row, reason)
    else:
        for attr in dict.fromkeys(n.partition(".")[0] for n in (s.wipe if s.wipe is not None else s.text)):
            value = getattr(row, attr)
            new = _after_removal(s, attr, value)
            if new != value:
                kept[attr] = value
                setattr(row, attr, new)
    if s.after is not None:
        s.after(db, row)
    db.add(Removed(target_kind=rep.target_kind, target_id=rep.target_id, user_id=rep.target_user_id, report_id=rep.id,
                   sealed=seal_secret(json.dumps(kept)) if kept else "", expires_at=utcnow() + timedelta(days=RESTORE_DAYS)))
    db.flush()
    return True


def put_back(db: Session, rep: Report) -> bool:
    """After a successful appeal. True when the content is visible again; False when it cannot be (deleted in the
    chat or feed, or the copy has expired)."""
    held = _held(db, rep)
    found = find(db, rep.target_kind, rep.target_id)
    if held is None or found is None or found[1] is None:
        return False
    s, row = found
    if s.final or (held.expires_at.replace(tzinfo=UTC) if held.expires_at.tzinfo is None else held.expires_at) <= utcnow() and not held.sealed:
        return False
    if s.unhide is not None:
        s.unhide(db, row)
    for attr, value in (json.loads(open_secret(held.sealed) or "{}") if held.sealed else {}).items():
        if s.hide is not None or getattr(row, attr) == _after_removal(s, attr, value):  # keep what the author wrote since
            setattr(row, attr, value)
    if s.after is not None:
        s.after(db, row)
    held.restored_at, held.sealed = utcnow(), ""
    db.flush()
    return True


def settle(db: Session, rep: Report) -> None:
    """Staff decided that reported content stays: a feature that hid it by itself shows it again."""
    found = find(db, rep.target_kind, rep.target_id)
    if found is not None and found[1] is not None and found[0].settle is not None:
        found[0].settle(db, found[1])


# ---- keeping it small
def purge(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Job: delete the copies whose time is up. A copy with an open appeal waits for the answer."""
    now = now or utcnow()
    n = 0
    for row in db.scalars(select(Removed).where(Removed.sealed != "", Removed.expires_at <= now)):
        act = select(ModAction.id).where(ModAction.report_id == row.report_id)
        if db.scalar(select(Appeal.id).where(Appeal.action_id.in_(act), Appeal.status == "open").limit(1)) is None:
            row.sealed, n = "", n + 1
    db.flush()
    return {"purged": n}


def erase_user(db: Session, user_id: str) -> None:
    db.execute(delete(Removed).where(Removed.user_id == user_id))


def restorable_until(db: Session, rep: Report) -> datetime | None:
    held = _held(db, rep)
    if held is None:
        return None
    at = held.expires_at
    return at.replace(tzinfo=UTC) if at.tzinfo is None else at

"""Each group's files: listed by name and hash, then uploaded to the sealed room. The other side only learns "ready"."""
from __future__ import annotations

import re

from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Forbidden

from . import ground
from .access import _locked, _require_open, _sides
from .models import ScoreProposal
from .parties import tell

FILE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,119}")
HEX64 = re.compile(r"[0-9a-f]{64}")
MAX_FILES = 50


def submit_manifest(db: Session, pid: str, user_id: str, group_id: str, items: list[dict]) -> ScoreProposal:
    """List the files your group will use, by name and hash. The other side only learns when you are ready."""
    p, mine = _locked(db, pid, user_id)
    _require_open(p)
    if group_id not in _sides(p):
        raise BadRequest("group is not a party")
    if group_id != mine:
        raise Forbidden("you can only add files for your own group")
    named = {str(it.get("name", "")) for it in items}
    # a file that was listed but never arrived is dropped when a new list leaves it out: it would block the run for ever
    have = {f["name"]: f for f in (p.files or {}).get(group_id, []) if f["staged"] or f["name"] in named}
    fresh = []
    for it in items:
        name, sha = str(it.get("name", "")), str(it.get("sha256", "")).lower()
        if not FILE_NAME.fullmatch(name):
            raise BadRequest("file names may use letters, digits, dots, dashes and underscores")
        if not HEX64.fullmatch(sha):
            raise BadRequest("each file needs its SHA-256")
        if have.get(name, {}).get("sha256") != sha:
            have[name] = {"name": name, "sha256": sha, "staged": False}
            fresh.append({"name": name, "sha256": sha})
    if len(have) > MAX_FILES:
        raise BadRequest(f"at most {MAX_FILES} files for each group")
    if fresh:
        ground.call(db, "submit_manifest", p.session_id, group_id, user_id, fresh)
    p.files = {**(p.files or {}), group_id: sorted(have.values(), key=lambda f: f["name"])}
    p.manifests = {**(p.manifests or {}), group_id: len(have)}
    db.flush()
    return p


def stage_input(db: Session, pid: str, user_id: str, group_id: str, name: str, data: bytes) -> dict:
    p, mine = _locked(db, pid, user_id)
    _require_open(p)
    if group_id not in _sides(p):
        raise BadRequest("group is not a party")
    if group_id != mine:
        raise Forbidden("you can only add files for your own group")
    if not data:
        raise BadRequest("the file is empty")
    out = ground.call(db, "stage_input", p.session_id, group_id, user_id, name, data)
    files = [{**f, "staged": True} if f["name"] == name and f["sha256"] == out["sha256"] else f
             for f in (p.files or {}).get(group_id, [])]
    was_ready = side_ready(p, group_id)
    p.files = {**(p.files or {}), group_id: files}
    if side_ready(p, group_id) and not was_ready and all(side_ready(p, g) for g in _sides(p)):
        tell(db, p, "score.ready", "Both groups added their files; the score can run", skip=(user_id,))
    return out


def side_ready(p: ScoreProposal, group_id: str) -> bool:
    """Files listed, and (when a real program runs) every one of them uploaded, the program itself included."""
    from .view import side_ready as ready

    return ready(p, group_id)

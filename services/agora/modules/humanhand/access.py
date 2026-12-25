"""What a member may see of the things a record links to (registry titles, seals, vault entries), who they may name,
and which of the other modules are switched on. A record never shows an id or fingerprint of a linked thing to a
member who cannot open that thing."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core import release
from agora.core.groups import groups_of, is_member, member_ids
from agora.core.models import User
from agora.core.release_gate import FeatureUnavailable

# Evidence types that point at something with its own access rules.
GUARDED = ("seal", "ipregistry", "vault")


def running(module: str) -> bool:
    return release.is_running(module)


def item_state(db: Session, item_id: str, user_id: str) -> tuple[str, dict | None]:
    """("ok", {id, title, sha256}) | ("hidden", None) | ("unknown", None). "unknown" also when the registry is off:
    the reference is then kept as typed and never looked up."""
    if not item_id or not running("ipregistry"):
        return "unknown", None
    try:
        from agora.modules.ipregistry import api as ip

        for get in (ip.get_title, ip.get_record):
            found = get(db, item_id, user_id)
            if found:
                return "ok", {"id": item_id, "title": found.get("title") or "Registered item",
                              "sha256": found.get("sha256")}
            if get(db, item_id, None):  # exists, but not for this member
                return "hidden", None
    except (ImportError, FeatureUnavailable):
        pass
    return "unknown", None


def trail(db: Session, item_id: str, user_id: str) -> list[dict]:
    if item_state(db, item_id, user_id)[0] != "ok":
        return []
    try:
        from agora.modules.ipregistry import api as ip

        return ip.trail_for(db, item_id, user_id)
    except (ImportError, FeatureUnavailable):
        return []


def seal_for(db: Session, seal_id: str, user_id: str) -> dict | None:
    """The seal, only for its owner or a named approver."""
    if not running("seal"):
        return None
    try:
        from agora.modules.seal import api as seal_api

        s = seal_api.get_seal(db, seal_id)
    except (ImportError, FeatureUnavailable):
        return None
    if s and (s["owner_id"] == user_id or user_id in ((s.get("release_policy") or {}).get("approvers") or [])):
        return s
    return None


def can_see_evidence(db: Session, kind: str, ref: str, user_id: str) -> bool:
    if kind not in GUARDED or not ref:
        return True
    if kind == "seal":
        return seal_for(db, ref, user_id) is not None
    if kind == "ipregistry":
        return item_state(db, ref, user_id)[0] == "ok"
    if not running("vault"):
        return False
    try:
        from agora.modules.vault import api as vault_api

        return vault_api.entry_owner_id(db, ref) == user_id
    except (ImportError, FeatureUnavailable):
        return False


def check_evidence(db: Session, evidence: dict[str, Any], user_id: str) -> dict[str, Any]:
    """Before a reference is stored: the member adding it must be able to open it. Fills in its fingerprint."""
    kind, ref = evidence["type"], evidence["ref"]
    if kind not in GUARDED or not ref:
        return evidence
    module = {"seal": "seal", "ipregistry": "ipregistry", "vault": "vault"}[kind]
    if not running(module):
        raise ValueError("that kind of evidence is not available right now; add a file fingerprint instead")
    if not can_see_evidence(db, kind, ref, user_id):
        raise ValueError("evidence not found, or you do not have access to it")
    found = None
    if kind == "seal":
        found = seal_for(db, ref, user_id)
    elif kind == "ipregistry":
        found = item_state(db, ref, user_id)[1]
    if found and found.get("sha256"):
        if evidence["sha256"] and evidence["sha256"] != found["sha256"]:
            raise ValueError("the fingerprint does not match that item")
        evidence = {**evidence, "sha256": found["sha256"]}
    return evidence


def _shares_group(db: Session, a: str, b: str) -> bool:
    return any(is_member(db, g.id, b) for g in groups_of(db, a))


def may_name(db: Session, actor_id: str, user_id: str, group_id: str | None) -> bool:
    """Only people the member already works with can be named: the record's group, else a connection."""
    if actor_id == user_id:
        return True
    try:
        from agora.modules.moderation import api as moderation

        if moderation.is_blocked(db, actor_id, user_id):
            return False
    except (ImportError, FeatureUnavailable):
        pass
    if group_id:
        return is_member(db, group_id, user_id)
    try:
        from agora.modules.requests import api as requests

        if requests.are_connected(db, actor_id, user_id):
            return True
    except (ImportError, FeatureUnavailable):
        pass
    return _shares_group(db, actor_id, user_id)


def name_of(db: Session, user_id: str) -> str:
    u = db.get(User, user_id)
    if u is None or u.status == "deleted":
        return "(deleted account)"
    return u.display_name or "member"


def pickables(db: Session, user_id: str) -> dict[str, Any]:
    """Everything the screens let a member choose by name: their groups and the people in them, their connections,
    registered titles and seals."""
    def people(ids: list[str]) -> list[dict]:
        rows = [{"id": i, "name": name_of(db, i)} for i in ids if i != user_id]
        return sorted(rows, key=lambda r: r["name"].lower())

    groups = [{"id": g.id, "name": g.name, "members": people(member_ids(db, g.id, humans_only=True))}
              for g in groups_of(db, user_id)]
    connections: list[str] = []
    try:
        from agora.modules.requests import api as requests

        connections = requests.connections_of(db, user_id)
    except (ImportError, FeatureUnavailable):
        pass
    titles: list[dict] = []
    if running("ipregistry"):
        from agora.modules.ipregistry import api as ip

        for t in ip.export_user_data(db, user_id).get("titles", []):
            found = item_state(db, t.get("id") or t.get("title_id") or "", user_id)[1]
            if found:
                titles.append({"id": found["id"], "title": found["title"]})
    seals: list[dict] = []
    if running("seal"):
        from agora.modules.seal import api as seal_api

        for s in seal_api.export_user_data(db, user_id).get("seals", []):
            if s["kind"] != "human_hand_record":
                seals.append({"id": s["seal_id"], "kind": s["kind"].replace("_", " "), "sealed_at": str(s["created_at"])})
    return {"groups": groups, "connections": people(connections), "titles": titles, "seals": seals}

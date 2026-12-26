"""Clean Title: walk a Title's declared provenance and flag licence/consent conflicts for an intended use."""
from __future__ import annotations

import hashlib
import json
from collections import deque
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.errors import Conflict
from agora.core.ids import utcnow
from agora.core.release_gate import FeatureUnavailable

from . import findings as F
from .models import CleanReport

STATEMENT = ("This report covers only what members declared on Agora: the upstream items, licences and consent "
             "records linked to this item. It cannot detect undeclared training data or false declarations. It is "
             "not legal advice, does not say who owns anything, and is not a patent or official copyright "
             "registration; it cannot override the rights of a university, employer or funder.")
MAX_DEPTH = 8
MAX_NODES = 500
PRIVATE, NOT_SHOWN = "(private upstream item)", "(source of a private item)"


def _finding(code: str, edge: dict | None, depth: int, upstream: dict, links: list[dict] | None = None) -> dict:
    message, next_step = F.text(code)
    return {"code": code, "severity": F.severity(code), "message": message, "next_step": next_step, "depth": depth,
            "edge": {k: edge[k] for k in ("id", "title_id", "parent_title_id", "external")} if edge else None,
            "upstream": upstream, "links": links or []}


def _links(edge: dict, title_id: str | None = None) -> list[dict]:
    """Where to look: the item's page, the source's web address, evidence that is a web address."""
    out = [{"label": "Open the item", "title_id": title_id}] if title_id else []
    url = (edge.get("external") or {}).get("url") or ""
    out += [{"label": "Open the source", "url": url}] if url.startswith(("https://", "http://")) else []
    return out + [{"label": "Evidence", "url": e} for e in edge["evidence"] if str(e).startswith(("https://", "http://"))][:5]


def _mark(t: dict, edges: list[dict]) -> list[Any]:
    return [t["sha256"], t["status"], (t["terms"] or {}).get("id"), sorted(e["id"] for e in edges)]


def evaluate(db: Session, item_id: str, intended_use: dict | str, viewer_id: str | None = None,
             max_depth: int = MAX_DEPTH) -> dict[str, Any]:
    return _walk(db, item_id, intended_use, viewer_id, max_depth)[0]


def _walk(db: Session, item_id: str, intended_use: dict | str, viewer_id: str | None = None,
          max_depth: int = MAX_DEPTH) -> tuple[dict[str, Any], dict[str, Any]]:
    from agora.modules.ipregistry import api as ip

    use = ip.normalize_use(intended_use)
    root = ip.get_title(db, item_id)

    def evidence(node: str) -> dict[str, list]:
        """Evidence addresses as this viewer sees them on the item's page (outsiders see none)."""
        page = ip.get_title(db, node, viewer_id) if viewer_id is not None else None
        return {e["id"]: e["evidence"] for e in (page or {}).get("derived_from", [])}

    if root is None:
        raise LookupError("title not found")
    found: list[dict] = []
    upstream_items: list[dict] = []
    basis: dict[str, Any] = {}
    titles = {item_id: root}
    shown = {item_id: True}
    queue: deque[tuple[str, int]] = deque([(item_id, 1)])
    cut = False
    while queue:
        node, depth = queue.popleft()
        edges = ip.provenance(db, node)
        seen = evidence(node) if viewer_id is not None else {e["id"]: e["evidence"] for e in edges}
        basis[node] = _mark(titles[node], edges)
        for raw in edges:
            if depth > max_depth:
                if not any(f["code"] == "depth_limit_reached" for f in found):
                    found.append(_finding("depth_limit_reached", None, depth, {}))
                break
            # The names of what a private item is built on are as private as the item itself.
            e = {**raw, "evidence": seen.get(raw["id"], [])} if shown[node] else {**raw, "title_id": None, "external": raw["external"] and
                                         {"name": NOT_SHOWN, "url": "", "kind": raw["external"].get("kind")}, "evidence": []}
            links: list[dict] = []
            if e["parent_title_id"]:
                pid = e["parent_title_id"]
                parent = titles.get(pid) or ip.get_title(db, pid)
                if parent is None:
                    found.append(_finding("upstream_missing", e, depth, {"title": "A removed item"}))
                    continue
                visible = shown[node] and (viewer_id is None or ip.get_title(db, pid, viewer_id) is not None)
                e = e if visible else {**e, "parent_title_id": None}
                up = {"title_id": pid if visible else None, "item_kind": parent["item_kind"],
                      "title": parent["title"] if visible else PRIVATE,
                      "status": parent["status"], "licence": (parent["terms"] or {}).get("licence_key")}
                codes = ip.terms_conflicts(parent["terms"], use)
                if parent["status"] == "asserted":
                    codes.append("unverified_upstream_claim")
                elif parent["status"] == "disputed":
                    codes.append("disputed_upstream")
                kind = parent["item_kind"]
                links = _links(e, pid if visible else None)
                if pid not in titles:
                    if len(titles) >= MAX_NODES:
                        cut = True
                    else:
                        titles[pid], shown[pid] = parent, visible
                        queue.append((pid, depth + 1))
            else:
                ext = e["external"] or {}
                kind = ext.get("kind") or "dataset"
                terms = {"properties": ip.licence_properties(e["licence"])} if e["licence"] else None
                up = {"external": ext, "item_kind": kind, "title": ext.get("name") or ext.get("url"), "licence": e["licence"]}
                codes = ip.terms_conflicts(terms, use)
                if not (raw["external"] or {}).get("url") and not raw["evidence"]:
                    codes.append("unknown_external_source")
                links = _links(e)
            if kind == "dataset" and not e["consent_ref"]:
                codes.append("missing_consent_record")
            if "missing_licence" in codes and use["purpose"] == "research":
                codes = ["missing_licence_research" if c == "missing_licence" else c for c in codes]
            upstream_items.append({**up, "edge_id": e["id"], "depth": depth})
            found += [_finding(c, e, depth, up, links) for c in codes]
    if cut:
        found.append(_finding("node_limit_reached", None, 0, {}))
    own = {"title_id": item_id, "title": root["title"], "item_kind": root["item_kind"]}
    here = [{"label": "Open the item", "title_id": item_id}]
    if root["status"] != "confirmed":
        found.append(_finding("item_disputed" if root["status"] == "disputed" else "item_unconfirmed", None, 0, own, here))
    if not root["terms"]:
        found.append(_finding("own_terms_missing", None, 0, own, here))
    if not upstream_items and not any(f["code"] == "upstream_missing" for f in found):
        found.append(_finding("nothing_declared", None, 0, own, here))
    sev = {f["severity"] for f in found}
    status = "conflicts" if "conflict" in sev else ("warnings" if "warning" in sev else "clean")
    report = {"format": "agora-clean-title/v1", "item_id": item_id, "item_title": root["title"],
              "item_kind": root["item_kind"], "item_sha256": root["sha256"], "intended_use": use, "status": status,
              "findings": found, "upstream": upstream_items, "checked_at": utcnow().isoformat(), "max_depth": max_depth,
              "statement": STATEMENT}
    return report, basis


def check(db: Session, item_id: str, intended_use: dict | str, actor_id: str | None = None,
          deal_id: str | None = None, viewer_id: str | None = None) -> CleanReport:
    report, basis = _walk(db, item_id, intended_use, viewer_id)
    canon = canonical(report)
    sha = hashlib.sha256(canon).hexdigest()
    row = CleanReport(title_id=item_id, requested_by=actor_id, intended_use=report["intended_use"],
                      status=report["status"], report=report, report_sha256=sha, deal_id=deal_id, basis=basis)
    db.add(row)
    db.flush()
    try:
        from agora.modules.seal import api as seal_api

        row.seal_id = seal_api.seal_hash(db, actor_id or "system", sha, "clean_title_report",
                                         {"cleantitle_report_id": row.id})["seal_id"]
    except (ImportError, FeatureUnavailable):
        row.seal_id = None
    db.flush()
    events.publish(db, "cleantitle.checked", {"report_id": row.id, "title_id": item_id, "status": row.status,
                                              "deal_id": deal_id})
    return row


def canonical(report: dict) -> bytes:
    """The bytes behind `report_sha256` (and the seal)."""
    return json.dumps(report, sort_keys=True, default=str).encode()


REASONS = {"gone": "The item is no longer on Agora.", "file": "The item has a new version.", "status": "The item's status changed.",
           "terms": "The item's terms changed.", "sources": "The item's declared sources changed.",
           "upstream": "Something it is built on changed.", "date": "The planned date of use has passed.",
           "unknown": "This report is too old to compare."}


def stale_reasons(db: Session, row: CleanReport) -> list[str]:
    """Why the report no longer describes the item. Says nothing about which private source changed."""
    from agora.modules.ipregistry import api as ip

    if not row.basis:
        return [REASONS["unknown"]]
    out: list[str] = []
    for tid, old in row.basis.items():
        own = tid == row.title_id
        t = ip.get_title(db, tid)
        if t is None:
            out.append(REASONS["gone" if own else "upstream"])
            continue
        now = _mark(t, ip.provenance(db, tid))
        if now != old:
            out += [REASONS[k] for k, a, b in zip(("file", "status", "terms", "sources"), old, now, strict=True) if a != b] if own \
                else [REASONS["upstream"]]
    if str(row.intended_use.get("on") or "") < utcnow().date().isoformat():
        out.append(REASONS["date"])
    return [text for text in REASONS.values() if text in out]  # the item first: Postgres does not keep the order of `basis`


def attach_to_deal(db: Session, row: CleanReport, deal_id: str) -> CleanReport:
    if row.deal_id and row.deal_id != deal_id:
        raise Conflict("this report already belongs to another deal; run a new check for this one")
    if row.deal_id == deal_id:
        return row
    row.deal_id = deal_id
    db.flush()
    events.publish(db, "cleantitle.report_attached", {"report_id": row.id, "deal_id": deal_id, "status": row.status,
                                                      "seal_id": row.seal_id})
    return row


def summary(row: CleanReport) -> str:
    found = (row.report or {}).get("findings", [])
    n = {s: sum(1 for f in found if f["severity"] == s) for s in ("conflict", "warning")}
    if n["conflict"]:
        return f"{n['conflict']} {'conflict' if n['conflict'] == 1 else 'conflicts'} with this use"
    if n["warning"]:
        return f"{n['warning']} {'point' if n['warning'] == 1 else 'points'} to check, no conflict found"
    if any(f["code"] == "nothing_declared" for f in found):
        return "Nothing to check: no sources are declared"
    return "No conflict found in what was declared"


def to_dict(row: CleanReport) -> dict:
    return {**row.report, "report_id": row.id, "report_sha256": row.report_sha256, "seal_id": row.seal_id,
            "deal_id": row.deal_id, "requested_by": row.requested_by, "summary": summary(row)}


def for_deal(db: Session, deal_id: str) -> list[CleanReport]:
    return list(db.execute(select(CleanReport).where(CleanReport.deal_id == deal_id).order_by(CleanReport.created_at.desc())).scalars())

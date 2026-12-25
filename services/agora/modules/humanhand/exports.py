"""Exports: a journal AI-use disclosure draft, an inventorship-evidence bundle for a patent attorney and a printable
page. The verifiable file is in sealing.export."""
from __future__ import annotations

import html
from typing import Any

from sqlalchemy.orm import Session

from agora.core.ids import utcnow

from . import access, sealing
from . import service as S
from .models import HHRecord

JOURNAL_NOTE = ("Draft for the authors to edit. It follows common journal practice (e.g. ICMJE recommendations): AI "
                "tools are not listed as authors, their use is described in general terms in the methods or "
                "acknowledgements, and the human authors take responsibility for the content. Items marked "
                "(unverified) were not confirmed by the person named or were not sealed. Check your journal's policy.")
PATENT_NOTE = ("Evidence only. Inventorship is a legal determination made under the applicable law (for example "
               "Canadian or US patent law) by a patent agent, attorney, patent office or court, not by Agora. AI "
               "systems cannot be named as inventors in most jurisdictions. This bundle does not say whether "
               "anything is patentable or who the inventors are.")


def _names(items: list[str]) -> str:
    items = list(dict.fromkeys(items))
    if len(items) <= 1:
        return items[0] if items else ""
    return ", ".join(items[:-1]) + " and " + items[-1]


def journal_statement(db: Session, r: HHRecord, viewer_id: str | None = None) -> dict[str, Any]:
    d = S.record_dict(db, r, viewer_id)
    sealed = r.status == "sealed"
    tools = [a["agent_or_model"] for a in d["ai_involvement"]]
    tasks = sorted({t for a in d["ai_involvement"] for t in a["tasks"]})
    parts = []
    if tools:
        parts.append(f"AI tools ({_names(tools)}) were used to assist with: {', '.join(tasks) or 'unspecified tasks'}.")
    else:
        parts.append("No AI tool use was declared in this record.")
    by_cat: dict[str, list[str]] = {}
    for e in d["human_contributions"]:
        mark = "" if (e["confirmed"] and sealed) else " (unverified)"
        by_cat.setdefault(e["category_label"].lower(), []).append(e["name"] + mark)
    for cat, people in by_cat.items():
        parts.append(f"{cat.capitalize()}: {_names(people)}.")
    parts.append(("The human authors reviewed and edited all AI-assisted output and" if tools else "The human authors")
                 + " take full responsibility for the content of this work.")
    return {"format": "agora-ai-use-disclosure/v1", "record_id": r.id, "sealed": sealed, "seal_id": d["seal_id"],
            "statement_text": " ".join(parts), "note": JOURNAL_NOTE, "statement": S.STATEMENT}


def inventorship_bundle(db: Session, r: HHRecord, viewer_id: str) -> dict[str, Any]:
    d = S.record_dict(db, r, viewer_id)
    people: dict[str, dict] = {}
    for e in d["human_contributions"]:
        p = people.setdefault(e["user_id"], {"user_id": e["user_id"], "name": e["name"], "contributions": []})
        p["contributions"].append(e)
    proofs: dict[str, Any] = {}
    seal_ids = [r.seal_id] if r.seal_id else []
    # Evidence proofs only for seals this viewer can open.
    seal_ids += [ev["ref"] for e in d["human_contributions"] for ev in e["evidence"]
                 if ev["type"] == "seal" and ev["ref"] and access.seal_for(db, ev["ref"], viewer_id)]
    for sid in dict.fromkeys(seal_ids):
        b = sealing.seal_proof(db, sid)
        if b:
            proofs[sid] = b
    return {"format": "agora-inventorship-evidence/v1", "exported_at": utcnow().isoformat(), "note": PATENT_NOTE,
            "statement": S.STATEMENT, "record": d,
            "conception_entries": [e for e in d["human_contributions"] if e["category"] == "conception"],
            "by_person": list(people.values()), "ai_involvement": d["ai_involvement"],
            "item_trail": access.trail(db, r.item_id, viewer_id), "proofs": proofs,
            "unverified": [e["id"] for e in d["human_contributions"] if not e["confirmed"]]
            + ([] if r.status == "sealed" else ["record not sealed"]),
            "how_to_verify": "Download the verifiable record file and check it on Agora's verify page. Evidence "
                             "references point to ledger entries, file fingerprints and seals."}


def _esc(v: Any) -> str:
    return html.escape(str(v), quote=True)


def page(db: Session, r: HHRecord, viewer_id: str) -> dict[str, str]:
    """A self-contained page to read or print to PDF. Every value is escaped; it has no scripts."""
    d = S.record_dict(db, r, viewer_id)
    rows = []
    for e in d["human_contributions"]:
        refs = "".join(f"<li>{_esc(x.get('label') or x['type'])}"
                       + (f" <code>{_esc(x['sha256'])}</code>" if x.get("sha256") else "") + "</li>"
                       for x in e["evidence"])
        state = "confirmed" if e["confirmed"] else "not confirmed"
        rows.append(f"<section><h3>{_esc(e['category_label'])}</h3><p><b>{_esc(e['name'])}</b>, "
                    f"{_esc(e['happened_at'])} ({state})</p><p>{_esc(e['summary'])}</p>"
                    + (f"<ul>{refs}</ul>" if refs else "") + "</section>")
    ai = "".join(f"<li><b>{_esc(a['agent_or_model'])}</b>: {_esc(', '.join(a['tasks']) or 'tasks not listed')}</li>"
                 for a in d["ai_involvement"]) or "<li>No AI use was declared.</li>"
    status = (f"Sealed {_esc(d['sealed_at'])}. Fingerprint <code>{_esc(d['record_sha256'])}</code>"
              if r.status == "sealed" else "Draft, not sealed: nothing here is verified.")
    doc = ("<!doctype html><html lang=\"en\"><meta charset=\"utf-8\">"
           "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'\">"
           f"<title>{_esc(d['title'])}: Human Hand Record</title><style>body{{font:16px/1.5 system-ui;max-width:44em;"
           "margin:2em auto;padding:0 1em}code{word-break:break-all}section{border-top:1px solid #999}</style>"
           f"<h1>{_esc(d['title'])}</h1><p>Human Hand Record, version {d['version']}. {status}</p>"
           f"<h2>What people did</h2>{''.join(rows) or '<p>Nothing recorded yet.</p>'}<h2>How AI was used</h2>"
           f"<ul>{ai}</ul><hr><p><small>{_esc(S.STATEMENT)} This page is for reading; the verifiable copy is the "
           "record file.</small></p></html>")
    return {"filename": f"human-hand-record-{r.id[:8]}.html", "html": doc}

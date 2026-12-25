"""The CRediT statement as a file: readable text, JSON, or the author part of a JATS article (XML)."""
from __future__ import annotations

import json
import re
from typing import Any
from xml.sax.saxutils import escape, quoteattr

FORMATS = {"text": ("txt", "text/plain"), "json": ("json", "application/json"), "jats": ("xml", "application/xml")}
BASE = "https://credit.niso.org/"
# The taxonomy's own spelling (en dash) and address of each role.
OFFICIAL = {"Writing - original draft": ("Writing \u2013 original draft", "writing-original-draft"),
            "Writing - review & editing": ("Writing \u2013 review & editing", "writing-review-editing")}
_BAD_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def official(role: str) -> tuple[str, str]:
    name, slug = OFFICIAL.get(role, (role, role.lower().replace(" ", "-")))
    return name, f"{BASE}contributor-roles/{slug}/"


def _xml(value: str) -> str:
    return _BAD_XML.sub("", value)


def jats(statement: dict[str, Any]) -> str:
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<contrib-group>']
    for a in statement["authors"]:
        out += ['  <contrib contrib-type="author">', f'    <string-name>{escape(_xml(a["name"]))}</string-name>']
        for role in a["roles"]:
            name, uri = official(role)
            out.append(f'    <role vocab="credit" vocab-identifier="{BASE}" vocab-term={quoteattr(name)} '
                       f'vocab-term-identifier="{uri}">{escape(name)}</role>')
        out.append("  </contrib>")
    return "\n".join([*out, "</contrib-group>", ""])


def plain(statement: dict[str, Any]) -> str:
    lines = ["Author contributions", ""]
    lines += [f'{a["name"]}: {", ".join(official(r)[0] for r in a["roles"])}.' for a in statement["authors"] if a["roles"]]
    open_ = [f'{statement[k]} {k}' for k in ("unconfirmed", "disputed") if statement[k]]
    if open_:
        lines += ["", f"Check before you submit: {' and '.join(open_)} ledger entries (disputed ones are left out above)."]
    return "\n".join([*lines, "", f"Roles: CRediT, {BASE}", ""])


def export(statement: dict[str, Any], fmt: str) -> dict[str, str]:
    ext, media = FORMATS[fmt]
    # user ids are Agora's own: they mean nothing in a journal's system and stay out of the file
    clean = {**statement, "authors": [{k: v for k, v in a.items() if k != "user_id"} for a in statement["authors"]]}
    body = {"text": plain, "jats": jats, "json": lambda s: json.dumps(s, ensure_ascii=False, indent=2) + "\n"}[fmt](clean)
    slug = re.sub(r"[^A-Za-z0-9]+", "-", str(statement["subject_id"])).strip("-")[:60] or "paper"
    return {"filename": f"credit-{slug}.{ext}", "media_type": media, "content": body}

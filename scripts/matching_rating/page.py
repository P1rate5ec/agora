"""One self-contained HTML file per rater: no network, no external files. Profile text travels as JSON data and is
put on screen with textContent only."""
from __future__ import annotations

import base64
import hashlib
import json
from html import escape
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent


def safe_json(data: Any) -> str:
    """JSON that cannot close the script element it sits in, whatever the profile text says."""
    return (json.dumps(data, ensure_ascii=False).replace("&", "\\u0026").replace("<", "\\u003c")
            .replace(">", "\\u003e").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


def consent_html(delete_by: str, contact: str, count: int) -> str:
    """CONSENT.md (headings, paragraphs and "-" lists only) with the date and contact filled in."""
    text = (HERE / "CONSENT.md").read_text(encoding="utf-8")
    text = text.replace("{count}", str(count)).replace("{delete_by}", delete_by).replace("{contact}", contact)
    out = []
    for block in text.strip().split("\n\n"):
        lines = block.split("\n")
        if lines[0].startswith("# "):
            out.append(f"<h1>{escape(lines[0][2:])}</h1>")
        elif lines[0].startswith("## "):
            out.append(f"<h2>{escape(lines[0][3:])}</h2>")
        elif lines[0].startswith("- "):
            items: list[str] = []
            for line in lines:
                if line.startswith("- "):
                    items.append(line[2:])
                else:
                    items[-1] += " " + line.strip()
            out.append("<ul>" + "".join(f"<li>{escape(i)}</li>" for i in items) + "</ul>")
        else:
            out.append(f"<p>{escape(' '.join(lines))}</p>")
    return "\n".join(out)


def render(data: dict[str, Any]) -> str:
    js = (HERE / "page.js").read_text(encoding="utf-8")
    digest = base64.b64encode(hashlib.sha256(js.encode()).digest()).decode()
    parts = {
        "__SCRIPT_HASH__": digest,
        "__STYLE__": (HERE / "page.css").read_text(encoding="utf-8"),
        "__CONSENT__": consent_html(data["delete_by"], data["contact"], len(data["items"])),
        "__SCRIPT__": js,
        "__DATA__": safe_json(data),  # last, so nothing inside the data is ever treated as a placeholder
    }
    out = (HERE / "page.html").read_text(encoding="utf-8")
    for mark, value in parts.items():
        out = out.replace(mark, value)
    return out

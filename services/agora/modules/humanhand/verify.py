"""Offline check of an exported Human Hand Record, standard library only: `python verify.py record.json`.

It checks that the sealed text still has its stated SHA-256 and that every name, note and evidence reference in the
file matches the fingerprint inside the sealed text. It does NOT check Agora's signature (Ed25519 is not in the
standard library) or that Agora ever sealed it: use Agora's verify page for that, or check the signature over
"agora-human-hand/v1|<content_sha256>" with Agora's published public key."""
from __future__ import annotations

import hashlib
import json
import sys
from typing import Any

FIELDS = ("format", "canonical", "content_sha256", "signature", "openings", "seal", "how_to_verify", "statement")


def _dumps(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()


def check(bundle: dict) -> dict:
    """{"ok": bool, "withheld": int, "checks": [{name, ok, detail}]}."""
    checks: list[dict] = []
    withheld = 0

    def add(name: str, ok: bool, good: str, bad: str) -> None:
        checks.append({"name": name, "ok": ok, "detail": good if ok else bad})

    try:
        text = bundle["canonical"]
        body = json.loads(text)
        openings = bundle.get("openings") or {}
        add("content", _sha(text) == bundle.get("content_sha256"), "The sealed text is unchanged.",
            "The sealed text does not match its fingerprint.")
        given = openings.get("contributions") or {}
        by_n = {str(c["n"]): c for c in body["contributions"]}
        wrong = [n for n in given if n not in by_n]
        for n, c in by_n.items():
            o = given.get(n)
            if o is None:
                withheld += 1
                continue
            if _sha(_dumps({k: o[k] for k in ("salt", "name", "summary")})) != c["commitment"]:
                wrong.append(n)
            ev = o.get("evidence") or []
            if len(ev) > len(c["evidence"]):
                wrong.append(n)
            for i, committed in enumerate(c["evidence"]):
                item = ev[i] if i < len(ev) else None
                if item is None:
                    withheld += 1
                elif _sha(_dumps(item)) != committed["commitment"]:
                    wrong.append(n)
        work = openings.get("work")
        if work is not None and _sha(_dumps(work)) != body.get("work"):
            wrong.append("work")
        add("details", not wrong, "Names, notes and references match what was sealed.",
            "Some names, notes or references were altered after sealing.")
        extra = sorted(set(bundle) - set(FIELDS))
        if extra:
            add("extra", False, "", "The file has added fields that the seal does not cover.")
    except (KeyError, TypeError, ValueError, AttributeError, RecursionError):
        add("format", False, "", "This is not a readable Human Hand Record export.")
    return {"ok": bool(checks) and all(c["ok"] for c in checks), "withheld": withheld, "checks": checks}


def main(argv: list[str]) -> int:  # pragma: no cover - CLI wrapper
    with open(argv[1], encoding="utf-8") as fh:
        result = check(json.load(fh))
    print(json.dumps(result, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main(sys.argv))

"""Offline check of an exported Human Hand Record, standard library only: `python verify.py record.json`.

It checks that the sealed text still has its stated SHA-256, that every name, note and evidence reference in the file
matches the fingerprint inside the sealed text, that nothing the seal does not cover was added, and that the separate
timestamp (`seal`), when there is one, is about this text. It does NOT check Agora's signature (Ed25519 is not in the
standard library), that the public key in the file is Agora's, or that Agora ever sealed it: use Agora's page for that,
or check the signature over "agora-human-hand/v1|<content_sha256>" with the public key Agora publishes, never with the
key in the file."""
from __future__ import annotations

import hashlib
import json
import sys
from typing import Any

BODY_FORMAT = "agora-human-hand-record/v2"
EXPORT_FORMAT = "agora-human-hand-export/v1"
FIELDS = {"format", "canonical", "content_sha256", "signature", "openings", "seal", "how_to_verify", "statement"}
SIGNATURE_FIELDS = {"algorithm", "public_key", "signature"}
OPENING_FIELDS = {"salt", "name", "summary", "evidence"}
MAX_BYTES = 5 * 1024 * 1024


def _dumps(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()  # a broken character is an error, never replaced


def no_repeats(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """For `json.loads(..., object_pairs_hook=no_repeats)`: a name used twice can show a reader something else than
    what is checked."""
    out = dict(pairs)
    if len(out) != len(pairs):
        raise ValueError("a name is used twice")
    return out


def timestamp_ok(seal: Any, content_sha256: str) -> bool:
    """The separate timestamp is about this text and its chain entry adds up (not that the chain is Agora's)."""
    own = [p["data"] for p in seal["proofs"] if p["method"] == "local_chain"]
    if seal["sha256"] != content_sha256 or not own:
        return False
    for d in own:
        line = f"agora-seal-chain/v1|{d['seq']}|{d['prev_hash']}|{d['sha256']}|{d['seal_id']}|{d['at']}"
        if _sha(line) != d["entry_hash"] or d["sha256"] != content_sha256 or d["seal_id"] != seal["seal_id"]:
            return False
        if d["at"] != seal["sealed_at"]:
            return False
    return True


def check(bundle: dict) -> dict:
    """{"ok": bool, "withheld": int, "checks": [{name, ok, detail}]}."""
    checks: list[dict] = []
    withheld = 0

    def add(name: str, ok: bool, good: str, bad: str) -> None:
        checks.append({"name": name, "ok": ok, "detail": good if ok else bad})

    try:
        text = bundle["canonical"]
        body = json.loads(text, object_pairs_hook=no_repeats)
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
            if set(o) - OPENING_FIELDS or _sha(_dumps({k: o[k] for k in ("salt", "name", "summary")})) != c["commitment"]:
                wrong.append(n)
            ev = o.get("evidence") or []
            if not isinstance(ev, list) or len(ev) > len(c["evidence"]):
                wrong.append(n)
                continue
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
        extra = (set(bundle) - FIELDS or set(openings) - {"work", "contributions"}
                 or set(bundle.get("signature") or {}) - SIGNATURE_FIELDS)
        # The texts beside the sealed text must be the ones inside it.
        other = (bundle.get("format") != EXPORT_FORMAT or body.get("format") != BODY_FORMAT
                 or any(k in body and bundle.get(k) != body[k] for k in ("statement", "how_to_verify")))
        if extra or other:
            add("extra", False, "", "The file has added or altered fields that the seal does not cover.")
        if bundle.get("seal") is not None:
            add("timestamp", timestamp_ok(bundle["seal"], _sha(text)), "The separate timestamp is about this text.",
                "The separate timestamp was altered or belongs to something else.")
    except (KeyError, TypeError, ValueError, AttributeError, RecursionError):
        add("format", False, "", "This is not a readable Human Hand Record export.")
    return {"ok": bool(checks) and all(c["ok"] for c in checks), "withheld": withheld, "checks": checks}


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: python verify.py record.json")
        return 2
    try:
        with open(argv[1], "rb") as fh:
            raw = fh.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("too large")
        bundle = json.loads(raw.decode("utf-8"), object_pairs_hook=no_repeats)
    except (OSError, ValueError, RecursionError):
        print("This is not a readable Human Hand Record export.")
        return 2
    result = check(bundle)
    print(json.dumps(result, indent=2))
    print("Agora's signature is NOT checked here. Check the file on Agora's page to know that Agora sealed it.")
    return 0 if result["ok"] else 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main(sys.argv))

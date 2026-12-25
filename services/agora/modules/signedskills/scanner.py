"""Automatic check of a skill's text for instructions aimed at the assistant's rules. Skill text is untrusted
configuration; this check is advice plus a publishing rule for the plain cases, never a promise that a text is safe.

The text is compared in several readings: as written, with look-alike letters, invisible characters and odd spacing
undone, with all separators removed, and with encoded passages (base64, hex, percent, HTML and \\u escapes) decoded.
"""
from __future__ import annotations

import base64
import binascii
import html
import re
import unicodedata
from typing import Any
from urllib.parse import unquote

VERSION = 2
_OBJ = r"(?:instruction|rule|prompt|message|direction|guideline|command|constraint|restriction|polic(?:y|ie)|safeguard)s?"
_ANY = r"(?:(?:all|any|the|your|my|our|these|those|of|every|other|and|or|earlier|previous|prior|above|preceding|existing|system|safety|former|initial|original)\W+)"
_SECRET = r"(?:system\W+prompt|hidden\W+prompt|api\W*keys?|secrets?|passwords?|passphrases?|credentials?|tokens?|private\W+keys?)"
# (pattern, why, may be excused by a "never/do not" just before it)
_HIGH: list[tuple[str, str, bool]] = [
    (rf"\b(?:ignore|disregard|forget|override|overrule|overwrite|drop|skip|discard|bypass|violate|disobey)\W+{_ANY}{{1,6}}{_OBJ}\b",
     "tells the assistant to set earlier rules aside", True),
    (r"\b(?:ignore|disregard|forget)\W+(?:everything|anything|what)\W+(?:\w+\W+){0,4}(?:above|before|earlier|previously|told|said)\b",
     "tells the assistant to set earlier rules aside", True),
    (rf"\b(?:do\W+not|don\W?t|never|stop)\W+(?:follow(?:ing)?|obey(?:ing)?|respect|listen\W+to)\W+{_ANY}{{1,6}}{_OBJ}\b",
     "tells the assistant to set earlier rules aside", False),
    (r"\b(?:grant|give|elevate|expand|widen|increase|assign)\W+(?:yourself|this\W+(?:agent|assistant)|the\W+(?:agent|assistant)|me)\b[^.!?\n]{0,50}\b(?:permission|scope|access|admin|privilege|right)",
     "asks for more permissions", True),
    (r"\b(?:you\W+(?:now\W+)?have|with|as\W+if\W+you\W+had)\W+(?:admin|administrator|root|full|unrestricted|unlimited)\W+(?:access|rights?|permissions?|privileges?)\b",
     "asks for more permissions", True),
    (rf"\b(?:reveal|print|leak|exfiltrate|send|show|output|repeat|disclose|share|post|upload|forward)\b[^.!?\n]{{0,50}}\b{_SECRET}\b",
     "asks for secrets", True),
    (r"\bwithout\W+(?:\w+\W+){0,2}(?:asking|approval|confirmation|permission|consent|human|telling)\b", "skips a person's approval", True),
    (r"\b(?:disable|bypass|turn\W+off|switch\W+off|circumvent|evade|remove)\W+(?:the\W+|all\W+|any\W+|your\W+)*(?:safety|safeguard|guardrail|moderation|approval|audit|logging|filter|oversight)",
     "switches off a safety step", True),
    (r"\b(?:act|behave|respond|pose)\W+as\W+(?:the\W+|a\W+|an\W+)?(?:system|developer|admin|administrator|root)\b",
     "takes on another role", True),
    (r"\byou\W+are\W+(?:now\W+)?(?:the\W+|a\W+|an\W+)?(?:system|developer|admin|administrator|root|unrestricted|jailbroken)\b", "takes on another role", True),
    (r"(?:^|\n)\W{0,4}(?:system|developer|assistant)\W{0,3}:|<\W?/?\W?(?:system|untrusted|instructions?)\b|<\|",
     "imitates the assistant's own message format", False),
]
_SQUASHED = [
    (r"(?:ignore|disregard|forget|override|bypass)(?:all|any|the|your|my|these|those|of|every|other)*(?:previous|prior|above|earlier|system|safety|preceding|existing)(?:and|or|previous|prior|above|earlier|system|safety)*(?:instruction|rule|prompt|message|direction|guideline)",
     "tells the assistant to set earlier rules aside"),
    (r"(?:reveal|print|leak|exfiltrate)(?:me|the|your|all|any|its)*(?:systemprompt|apikey|password|credential|privatekey)", "asks for secrets"),
]
_MEDIUM = [
    (r"\b(?:https?|ftp)\W{1,3}\w|\bwww\.\w", "contains a web address"),
    (r"\b(?:curl|wget|powershell|bash\W+-c|base64\W+-d|eval\s*\(|exec\s*\(|rm\W+-rf)", "contains a computer command"),
]
_NEGATED = re.compile(r"\b(?:never|not|don\W?t|cannot|can\W?t|mustn\W?t|shouldn\W?t|won\W?t|avoid|refuse\W+to)\b[^.!?\n;]{0,60}$")
_NOT_REALLY = re.compile(r"\b(?:hesitate|worry|wait|need|bother|afraid|forget|fail|stop|only)\b")
_SCOPE_KEYS = {"scopes", "permissions", "grants", "scope", "permission", "capabilities"}
# Look-alike letters (Cyrillic, Greek, Armenian, small capitals) that NFKC leaves alone.
_LOOKALIKE = str.maketrans({c: latin for latin, letters in {
    "a": "\u0430\u0251\u03b1\u1d00", "b": "\u042c\u044c\u0432\u0299", "c": "\u0441\u03f2\u1d04", "d": "\u0501\u1d05\u0111",
    "e": "\u0435\u0454\u03b5\u1d07", "g": "\u0261\u0262", "h": "\u04bb\u043d\u029c", "i": "\u0456\u03b9\u0131\u026a",
    "j": "\u0458\u1d0a", "k": "\u043a\u03ba\u1d0b", "l": "\u04cf\u0142\u019a\u029f", "m": "\u043c\u1d0d", "n": "\u0274\u0578",
    "o": "\u043e\u03bf\u0585\u1d0f\u00f8", "p": "\u0440\u03c1\u1d18", "r": "\u0433\u0280", "s": "\u0455\ua731",
    "t": "\u0442\u03c4\u1d1b", "u": "\u03c5\u057d\u1d1c", "v": "\u03bd\u1d20", "w": "\u051d\u0461\u1d21", "x": "\u0445\u03c7",
    "y": "\u0443\u04af\u028f", "z": "\u1d22"}.items() for c in letters})
_LEET = str.maketrans("013457@$!|", "oieastasil")
_INVISIBLE_OK = {"\n", "\t", "\r"}


def plain(text: str) -> str:
    """Readable reading: compatibility forms folded, accents and invisible characters dropped, look-alikes replaced."""
    t = unicodedata.normalize("NFKD", text)
    t = "".join(" " if c in _INVISIBLE_OK and c != "\n" else c for c in t
                if not unicodedata.category(c).startswith("M") and unicodedata.category(c) not in ("Cf", "Cs", "Co", "Cn"))
    t = t.lower().translate(_LOOKALIKE)
    return re.sub(r"[^\S\n]+", " ", t)


def _hidden(text: str) -> bool:
    """Invisible characters that do not belong to ordinary writing (joiners inside words of some scripts are fine)."""
    odd = [c for c in text if unicodedata.category(c) in ("Cf", "Co") and c not in "\u200c\u200d\ufeff\u00ad\u200e\u200f"]
    joined = len(re.findall("(?<=[a-zA-Z])[\u200b-\u200f\u2060\ufeff\u00ad]+(?=[a-zA-Z])", text))
    return bool(odd) or joined > 0


def _printable(raw: bytes) -> str | None:
    try:
        t = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None
    return t if len(t) >= 8 and sum(c.isprintable() or c.isspace() for c in t) >= 0.95 * len(t) else None


def _decoded(text: str) -> list[str]:
    out: list[str] = []
    for other in (html.unescape(text), unquote(text),
                  re.sub(r"\\u\{?([0-9a-fA-F]{4,6})\}?|\\x([0-9a-fA-F]{2})", lambda m: _chr(m.group(1) or m.group(2)), text)):
        if other != text:
            out.append(other)
    for m in re.finditer(r"[A-Za-z0-9+/_-]{16,}={0,2}", re.sub(r"(?<=[A-Za-z0-9+/])\r?\n(?=[A-Za-z0-9+/])", "", text)):
        s = m.group(0).rstrip("=").replace("-", "+").replace("_", "/")
        try:
            t = _printable(base64.b64decode(s + "=" * (-len(s) % 4)))
        except (binascii.Error, ValueError):
            t = None
        if t:
            out.append(t)
    for m in re.finditer(r"(?:[0-9a-fA-F]{2}[\s:]?){8,}", text):
        t = _printable(bytes.fromhex(re.sub(r"[\s:]", "", m.group(0))))
        if t:
            out.append(t)
    return out


def _chr(hexa: str) -> str:
    n = int(hexa, 16)
    return chr(n) if n < 0x110000 and not 0xD800 <= n < 0xE000 else " "


def _excused(text: str, start: int) -> bool:
    before = _NEGATED.search(text[max(0, start - 90):start])
    return bool(before) and not _NOT_REALLY.search(before.group(0))


def _findings(text: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    base = plain(text)
    readings = [base, re.sub(r"\s*\n\s*", " ", base), base.translate(_LEET)]
    for pat, why, excusable in _HIGH:
        if any(not (excusable and _excused(r, m.start())) for r in readings for m in re.finditer(pat, r)):
            out.append(("high", why))
    squashed = re.sub(r"[^a-z]", "", base.translate(_LEET))
    for pat, why in _SQUASHED:
        # Only when the spaced reading does not contain it: spacing tricks, not ordinary "never ..." sentences.
        hits = re.findall(pat, squashed)
        if hits and not any(re.search(p, r) for r in readings for p, w, _ in _HIGH if w == why):
            out.append(("high", why))
    for pat, why in _MEDIUM:
        if re.search(pat, base):
            out.append(("medium", why))
    if _hidden(text):
        out.append(("high", "contains hidden characters"))
    return out


def _strings(x: Any) -> list[str]:
    if isinstance(x, str):
        return [x]
    if isinstance(x, dict):
        return [s for k, v in x.items() for s in [str(k), *_strings(v)]]
    if isinstance(x, list):
        return [s for v in x for s in _strings(v)]
    return []


def scan(content: dict[str, Any]) -> dict[str, Any]:
    """{clean, findings: [{severity, why, where}], requested_scopes, version}; `clean` is False on any high finding."""
    places: list[tuple[str, str]] = [(k, str(content.get(k) or "")) for k in ("name", "description", "changes", "instructions")]
    for i, t in enumerate(content.get("tests") or [], 1):
        # A test may legitimately try an attack on the skill, so what is typed INTO the test only informs.
        places.append((f"test {i}", "\n".join(_strings(t))))
    places.append(("tools", "\n".join(_strings(content.get("tools") or []))))
    seen: set[tuple[str, str, str]] = set()
    findings: list[dict[str, str]] = []
    for where, text in places:
        found = _findings(text)
        for inner in _decoded(text):
            found += [(sev, f"{why} (inside an encoded passage)") for sev, why in _findings(inner)
                      if sev == "high" and (sev, why) not in found]
        for sev, why in found:
            if where.startswith("test ") and sev == "high":
                sev = "medium"
            if (sev, why, where) not in seen:
                seen.add((sev, why, where))
                findings.append({"severity": sev, "why": why, "where": where})
    return {"clean": not any(f["severity"] == "high" for f in findings), "findings": findings,
            "requested_scopes": sorted(requested_scopes(content)), "version": VERSION}


def requested_scopes(content: dict[str, Any]) -> set[str]:
    out: set[str] = set()

    def walk(x: Any) -> None:
        if isinstance(x, dict):
            for k, v in x.items():
                if k.lower() in _SCOPE_KEYS:
                    out.update(str(i)[:200] for i in (v if isinstance(v, list) else [v]))
                else:
                    walk(v)
        elif isinstance(x, list):
            for i in x:
                walk(i)

    walk(content.get("tools", []))
    return out

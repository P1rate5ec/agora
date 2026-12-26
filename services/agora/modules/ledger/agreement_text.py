"""The words of an agreement: template, limits, the exact text that is signed and sealed, differences, plain-text copy."""
from __future__ import annotations

import difflib
import hashlib
import json
from typing import Any

from agora.core.errors import BadRequest

from .models import LedgerAgreement, LedgerAgreementVersion, LedgerSignature

DISCLAIMER = (
    "This is a plain-language agreement between collaborators. It is not legal advice and may not be a "
    "legally binding contract; talk to a lawyer or your institution's research office if you need that."
)
SECTION_KEYS = ["goals", "roles", "authorship", "data_sharing", "code_sharing", "changes"]
LABELS = {"goals": "Goals", "roles": "Who does what", "authorship": "Authorship", "data_sharing": "Sharing data",
          "code_sharing": "Sharing code", "changes": "Changing or ending this agreement"}
TEMPLATE: dict[str, str] = {
    "goals": "What we want to achieve together, and by when:",
    "roles": "Who does what (one line per person):",
    "authorship": "How authorship order is decided and how it changes if contributions change:",
    "data_sharing": "Who may use the data, where it is stored, what may be shared outside the group:",
    "code_sharing": "Who may use the code, licence for release, who maintains it:",
    "changes": "Changes need everyone's signature on a new version. Anyone may leave or end this agreement by telling the group.",
}
MAX_SECTION, MAX_EXTRA, MAX_KEY = 10_000, 10, 80


def template() -> dict[str, Any]:
    return {"sections": dict(TEMPLATE), "labels": dict(LABELS), "order": list(SECTION_KEYS), "disclaimer": DISCLAIMER,
            "max_section_length": MAX_SECTION, "max_extra_sections": MAX_EXTRA}


def label(key: str) -> str:
    return LABELS.get(key) or key.removeprefix("x_").strip() or "More"


def clean_sections(sections: dict[str, Any] | None) -> dict[str, str]:
    """The six standard sections plus up to MAX_EXTRA own ones (`x_<title>`; an empty own section is dropped). Text
    that is too long is refused, never cut: nobody should sign a text that lost its end."""
    out = dict(TEMPLATE)
    for k, val in (sections or {}).items():
        if k not in SECTION_KEYS and not k.startswith("x_"):
            raise BadRequest(f"unknown section {k[:MAX_KEY]}")
        text = str(val)
        if len(text) > MAX_SECTION:
            raise BadRequest(f"section '{label(k)[:MAX_KEY]}' is too long (at most {MAX_SECTION} characters)")
        if k.startswith("x_"):
            if not k[2:].strip() or len(k) > MAX_KEY:
                raise BadRequest(f"an own section needs a title of 1 to {MAX_KEY - 2} characters")
            if not text.strip():
                out.pop(k, None)
                continue
        out[k] = text
    if sum(1 for k in out if k.startswith("x_")) > MAX_EXTRA:
        raise BadRequest(f"at most {MAX_EXTRA} own sections")
    return out


def ordered(sections: dict[str, str]) -> list[str]:
    return [k for k in SECTION_KEYS if k in sections] + sorted(k for k in sections if k not in SECTION_KEYS)


def content(a: LedgerAgreement, v: LedgerAgreementVersion) -> dict[str, Any]:
    return {"agreement_id": a.id, "group_id": a.group_id, "title": a.title, "version": v.version, "sections": v.sections,
            "authorship_order": v.authorship_order, "parties": sorted(v.parties), "disclaimer": DISCLAIMER}


def content_sha256(a: LedgerAgreement, v: LedgerAgreementVersion) -> str:
    """Fingerprint of what a person signs. It changes with any word, the order of authors or the list of people."""
    return hashlib.sha256(_canonical(content(a, v)).encode()).hexdigest()


def _canonical(value: dict[str, Any]) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def sealed_text(a: LedgerAgreement, v: LedgerAgreementVersion, sigs: list[LedgerSignature]) -> str:
    return _canonical({**content(a, v), "signatures": sorted([s.user_id, s.signed_at.isoformat()] for s in sigs)})


def _line_diff(old: str, new: str) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for line in difflib.ndiff(old.splitlines(), new.splitlines()):
        if line[:2] == "? ":
            continue
        out.append({"op": {"  ": "same", "- ": "removed", "+ ": "added"}[line[:2]], "text": line[2:]})
    return out


def diff(old: LedgerAgreementVersion, new: LedgerAgreementVersion) -> dict[str, Any]:
    keys = ordered({**old.sections, **new.sections})
    sections = [{"key": k, "label": label(k), "lines": _line_diff(old.sections.get(k, ""), new.sections.get(k, ""))}
                for k in keys if old.sections.get(k, "") != new.sections.get(k, "")]
    return {"from": old.version, "to": new.version, "sections": sections,
            "authorship_order": {"changed": old.authorship_order != new.authorship_order, "from": old.authorship_order,
                                 "to": new.authorship_order},
            "parties": {"joined": [p for p in new.parties if p not in old.parties],
                        "left": [p for p in old.parties if p not in new.parties]},
            "changed": bool(sections) or old.authorship_order != new.authorship_order or set(old.parties) != set(new.parties)}


def as_text(a: LedgerAgreement, v: LedgerAgreementVersion, sigs: list[LedgerSignature], names: dict[str, str]) -> str:
    """A readable copy to keep: every section, who signed and when, and how to check it."""
    def who(uid: str) -> str:
        return names.get(uid, "Former member")

    signed = {s.user_id: s.signed_at for s in sigs}
    lines = [a.title, f"Version {v.version}", ""]
    if v.status not in ("active", "superseded"):
        lines += ["NOT SIGNED BY EVERYONE: this version is not in force.", ""]
    for k in ordered(v.sections):
        lines += [label(k).upper(), v.sections[k], ""]
    if v.authorship_order:
        lines += ["AUTHORSHIP ORDER", *(f"{i}. {who(u)}" for i, u in enumerate(v.authorship_order, 1)), ""]
    lines += ["SIGNATURES", *(f"- {who(p)}: " + (f"signed {signed[p]:%Y-%m-%d %H:%M} UTC" if p in signed else "not signed")
                              for p in v.parties), ""]
    if v.sha256:
        lines += [f"SHA-256 of the sealed record: {v.sha256}", ""]
    return "\n".join([*lines, DISCLAIMER, ""])

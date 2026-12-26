"""The authorship terms every lab signs. The text is stored when the protocol is frozen and never rebuilt after."""
from __future__ import annotations

from .models import MHStudy

RULES = ("alphabetical_by_lab", "submission_order", "proposer_first_then_alphabetical", "proposer_first_then_submission_order")
DISCLAIMER = ("This is a shared statement of intent between labs, not legal advice and not a legally binding contract. "
              "Institutions may need their own approvals (ethics, data sharing). Agora does not check ethics approvals.")
_ORDER = {
    "alphabetical_by_lab": "Authors are listed alphabetically by lab name, and the proposer is listed last.",
    "submission_order": "Authors are listed in the order labs submitted their data, and the proposer is listed last.",
    "proposer_first_then_alphabetical": "The proposer is listed first, then labs alphabetically by lab name.",
    "proposer_first_then_submission_order": "The proposer is listed first, then labs in the order they submitted their data.",
}


def draft_terms(s: MHStudy, protocol_hash: str | None = None) -> str:
    deadline = s.deadline.strftime("%Y-%m-%d %H:%M UTC") if s.deadline else "not set yet"
    ethics = ("7. Each lab needs ethics approval (or a written exemption) from its own institution, and gives its "
              "reference before returning data.\n" if s.ethics_required else "")
    return (
        f"Many Hands collaboration terms for: {s.title}\n"
        "1. The proposer is an author. Every participating lab that returns valid data by the deadline is an author "
        "of the pooled paper, through the person who signs for the lab.\n"
        f"2. {_ORDER[s.authorship_rule]}\n"
        "3. A lab that returns data after the deadline, before the results are released, has its data included and "
        "marked late, and is thanked in the acknowledgements, not listed as an author.\n"
        "4. Protocol deviations must be declared with each submission.\n"
        f"5. At least {s.min_labs} labs must return data. Results stay blinded until the deadline, or until every lab "
        "has returned data and sign-ups are full or closed. They are then released to the proposer and the labs "
        "whose data is in them.\n"
        f"6. Deadline: {deadline}. The proposer may move it later, never earlier. The protocol itself cannot change.\n"
        f"{ethics}"
        f"Extra terms: {s.authorship_terms or 'none'}\n"
        + (f"Protocol fingerprint: {protocol_hash}\n" if protocol_hash else "")
        + DISCLAIMER
    )


def terms_of(s: MHStudy) -> str:
    return s.frozen_terms or draft_terms(s)


def unique_labels(named: list[tuple[str, str]]) -> dict[str, str]:
    """{lab_id: display label}; two labs with one name get "Name (2)" so neither overwrites the other."""
    out: dict[str, str] = {}
    used: set[str] = set()
    for lab_id, name in named:
        base, n = name or "Unnamed lab", 1
        label = base
        while label.casefold() in used:
            n += 1
            label = f"{base} ({n})"
        used.add(label.casefold())
        out[lab_id] = label
    return out

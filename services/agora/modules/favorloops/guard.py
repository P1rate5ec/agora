"""Rule check for things that cannot legally or safely be traded. Hits go to moderator review, never into the graph.

This is a conservative keyword screen, not legal advice and not a compliance system. See README.
"""
from __future__ import annotations

import re

_RULES: dict[str, str] = {
    "human_samples": r"\b(human|patient|donor|clinical)\b.{0,40}\b(sample|samples|tissue|blood|serum|plasma|dna|cells?|biopsy|specimen)s?\b",
    "controlled_substances": r"\b(controlled substance|opioid|fentanyl|ketamine|cocaine|amphetamine|psilocybin|cannabis|lsd)s?\b",
    "select_agents": r"\b(select agent|anthrax|ebola|smallpox|botulinum|ricin|pathogen(?:ic|s)?|live virus(?:es)?|toxins?)\b",
    "radioactive": r"\b(radioactive|radioisotopes?|fissile|enriched uranium|isotope sources?)\b",
    "export_controlled": r"\b(export[- ]controlled|itar|ear99|dual[- ]use|missiles?|munitions?|weapons?|explosives?|nerve agents?)\b",
    "money": r"\b(pay(?:ments?|ing|s)?|paid (?:work|service)|cash|bitcoin|crypto|per hour rate|invoices?)\b|[$€£]\s?\d",
    "animal_or_endangered": r"\b(live animals?|CITES[- ]listed|endangered)\b",
}
_COMPILED = {k: re.compile(v, re.IGNORECASE | re.DOTALL) for k, v in _RULES.items()}


def check_item(title: str, description: str, tags: list[str], category: str) -> list[str]:
    text = " ".join([title, description, " ".join(tags)])
    reasons = [k for k, rx in _COMPILED.items() if rx.search(text)]
    if category not in CATEGORIES:
        reasons.append("unknown_category")
    return reasons


CATEGORIES = {"skill", "instrument_time", "reagent", "code_review", "proofreading", "compute", "other"}

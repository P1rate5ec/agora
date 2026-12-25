"""What each finding means in plain words, how serious it is, and what to do next."""
from __future__ import annotations

CONFLICT_CODES = {"research_only", "non_commercial", "field_of_use", "no_derivatives", "expired", "disputed_upstream", "item_disputed"}
WARNING_CODES = {"share_alike", "unknown_properties", "missing_consent_record", "unverified_upstream_claim", "upstream_missing",
                 "unknown_external_source", "depth_limit_reached", "node_limit_reached", "missing_licence_research", "item_unconfirmed"}
# code -> (what we found, what to do next)
TEXTS: dict[str, tuple[str, str]] = {
    "missing_licence": ("No licence is declared for this upstream item.",
                        "Ask its owners for terms, or look up the licence and add it to the source."),
    "missing_licence_research": ("No licence is declared for this upstream item (research use: check before relying on it).",
                                 "Ask its owners for terms before you share or publish work built on it."),
    "research_only": ("Upstream terms allow research use only; the intended use is commercial or redistribution.",
                      "Ask the owners for separate permission, or replace this source."),
    "non_commercial": ("Upstream terms forbid commercial use (e.g. CC BY-NC).",
                       "Ask the owners for a commercial licence, or replace this source."),
    "field_of_use": ("Upstream terms limit use to a field of use that does not match the intended field.",
                     "Compare the fields; if yours is not covered, ask the owners to extend the terms."),
    "no_derivatives": ("Upstream terms forbid derivatives.", "Ask the owners for permission to adapt it, or replace this source."),
    "expired": ("Upstream terms expired before the intended use date.", "Ask the owners to renew the terms."),
    "share_alike": ("Upstream terms carry a share-alike obligation that may apply to this item.",
                    "Read those terms: your item may have to be shared under the same ones."),
    "attribution": ("Upstream terms require attribution.", "Name this source wherever the item is used or published."),
    "unknown_properties": ("Upstream terms are custom text without declared properties; a person must read them.",
                           "Read the full terms. If unsure, ask the owners or a lawyer."),
    "missing_consent_record": ("Upstream dataset has no consent record linked.",
                               "If the data is about people, link the consent or ethics record. If not, say so in the source."),
    "unverified_upstream_claim": ("Upstream title is asserted, not confirmed by all its listed makers.",
                                  "Ask the people listed on it to confirm, or ask how sure its owner is."),
    "disputed_upstream": ("Upstream title is under dispute.", "Wait until that is settled, or replace this source."),
    "unknown_external_source": ("External source has no URL or evidence; it cannot be identified.",
                                "Add a web address or another way to find the source."),
    "depth_limit_reached": ("The provenance graph is deeper than the checker walks; items beyond were not checked.",
                            "Run a check on the deepest sources separately."),
    "node_limit_reached": ("There are more sources than one check can cover; the rest were not checked.",
                           "Run a check on the largest sources separately."),
    "upstream_missing": ("A declared upstream item no longer exists on Agora.", "Ask where it went, and declare the source again."),
    "item_disputed": ("Someone objects to this item's own title.", "Settle the objection before you rely on this item."),
    "item_unconfirmed": ("Not everyone listed on this item has confirmed it.", "Ask the people listed to confirm."),
    "own_terms_missing": ("This item has no terms of its own yet, so others cannot tell what they may do with it.",
                          "Attach terms to the item."),
    "nothing_declared": ("No sources are declared for this item, so there was nothing to check.",
                         "If it was built on other data, code or models, declare them and check again."),
}


def severity(code: str) -> str:
    if code in CONFLICT_CODES or code == "missing_licence":
        return "conflict"
    return "warning" if code in WARNING_CODES else "info"


def text(code: str) -> tuple[str, str]:
    return TEXTS.get(code, (code.replace("_", " "), "Ask the owner of this source."))

"""Idea Agreement terms and template. NOT reviewed by a lawyer (switching the feature on waits for that review)."""
from __future__ import annotations

import hashlib
import re
from typing import Any

from agora.core import release
from agora.core.errors import BadRequest

NOTICE = ("Ideas alone are generally not legally protectable. The seal proves what you wrote and when; it is not "
          "a patent or other IP right. The Idea Agreement is a template that has not been reviewed for your "
          "situation, and this is not legal advice. No equity is offered or accepted in Idea Market. "
          "Agora never holds funds.")
PUBLIC_WARNING = ("Everyone on Agora can read the title, teaser, fields and offered terms. Making something about an "
                  "invention public can end the chance of a patent on it, in many countries at once and for good; taking "
                  "it down later does not undo that. If a patent is possible, talk to a patent attorney or your "
                  "institution first. This is a general note, not legal advice. Confirm that you have read it to go on.")
DEFAULT_PCT, MAX_PCT, DEFAULT_YEARS, MAX_YEARS = 5.0, 25.0, 5, 20
MAX_CAP_MINOR = 10**12
CURRENCIES_WITHOUT_DEALS = ("USD", "EUR", "GBP")
KNOWN_KEYS = {"revenue_share_pct", "years", "cap_minor", "credit", "note", "amount_minor", "currency", "credit_share_pct"}
# v1 has NO equity (securities risk). "revenue share" is the only allowed use of the word "share".
_EQUITY = re.compile(r"\b(equity|shares|shareholder\w*|shareholding\w*|stock\w*|warrants?|options?|convertible|"
                     r"ownership stake|securit(?:y|ies))\b|(?<!revenue )(?<!revenue-)\bshare\b", re.IGNORECASE)


def mentions_equity(text: str) -> bool:
    return bool(_EQUITY.search(text.replace("_", " ")))


def pay_limits() -> tuple[list[str], int]:
    """What a deal can carry: a payment outside it could be signed but never made. While deals are switched off that is
    nothing (0); the currencies still serve the revenue share."""
    if not release.is_running("escrow"):
        return list(CURRENCIES_WITHOUT_DEALS), 0
    from agora.modules.escrow import api as escrow

    out = escrow.card_limits()
    return out["currencies"], out["max_deal_minor"]


def _whole(raw: dict[str, Any], key: str, low: int, high: int, what: str) -> int | None:
    v = raw.get(key)
    if v is None:
        return None
    if isinstance(v, bool) or int(v) != float(v):
        raise ValueError(key)
    if not low <= int(v) <= high:
        raise BadRequest(f"{what} must be between {low} and {high}")
    return int(v)


def normalize(raw: dict[str, Any] | None, stored: bool = False) -> dict[str, Any]:
    """Validated terms with defaults: credit + 5% of net revenue for 5 years, optional cap, no one-off payment.
    Instead of (or next to) a revenue share, the two can agree a share of the credit (`credit_share_pct`: the
    originator's part when everyone's credit for the result adds up to 100). Rejects equity.
    `stored`: terms that were accepted before; they may carry a payment although deals are switched off now."""
    raw = dict(raw or {})
    for key, value in raw.items():
        if key not in KNOWN_KEYS:
            if mentions_equity(key) or (isinstance(value, str) and mentions_equity(value)):
                raise BadRequest("equity, shares or other securities are not allowed in Idea Market terms (v1)")
            raise BadRequest(f"unknown term: {key[:40]}")
    note = str(raw.get("note") or "").strip()[:500]
    if mentions_equity(note):
        raise BadRequest("equity, shares or other securities are not allowed in Idea Market terms (v1)")
    currencies, most = pay_limits()
    try:
        pct = raw.get("revenue_share_pct", DEFAULT_PCT)
        pct = round(float(DEFAULT_PCT if pct is None else pct), 2)
        if not 0 <= pct <= MAX_PCT:
            raise BadRequest(f"revenue_share_pct must be between 0 and {MAX_PCT:g}")
        years = _whole(raw, "years", 1, MAX_YEARS, "years") or DEFAULT_YEARS
        cap = _whole(raw, "cap_minor", 1, MAX_CAP_MINOR, "cap_minor")
        if raw.get("amount_minor") and not most and not stored:
            raise BadRequest("one-off payments are not available here yet; agree a revenue share or credit instead")
        amount = _whole(raw, "amount_minor", 0, most or MAX_CAP_MINOR, "amount_minor") or None
        credit_share = _whole(raw, "credit_share_pct", 1, 100, "credit_share_pct")
    except (TypeError, ValueError, OverflowError) as exc:
        raise BadRequest("terms must be numbers") from exc
    currency = str(raw.get("currency") or "USD").upper()
    if currency not in currencies:
        raise BadRequest("currency must be one of: " + ", ".join(currencies))
    credit = bool(raw.get("credit", True)) or credit_share is not None
    if pct == 0 and not credit:
        raise BadRequest("terms need a revenue share, a credit, or both")
    return {"revenue_share_pct": pct, "years": years, "cap_minor": cap if pct else None, "credit": credit, "note": note,
            "amount_minor": amount, "currency": currency, "credit_share_pct": credit_share}


def money(minor: int, currency: str) -> str:
    return f"{minor // 100:,}.{minor % 100:02d} {currency}"


def agreement_text(title: str, sealed: str, seal_id: str, terms: dict[str, Any]) -> str:
    """The exact text both humans sign. It names the idea by title and sealed fingerprint only, never its content.
    `sealed` is empty for an idea sealed without a secret code: its plain hash would let a guess be tested."""
    currency = terms.get("currency") or "USD"
    cap = f"capped at {money(terms['cap_minor'], currency)} in total" if terms.get("cap_minor") else "no cap"
    pct = float(terms.get("revenue_share_pct") or 0)
    share = (f"3. Revenue share: {pct:g}% of net revenue from that product or work for {terms['years']} years from "
             f"first revenue, {cap}." if pct else "3. Revenue share: none.")
    credit = "the originator is credited as the source of the idea" if terms.get("credit") else "none"
    if terms.get("credit_share_pct"):
        credit += (f", with {terms['credit_share_pct']}% of the credit for the result (everyone's credit adds up "
                   "to 100%)")
    amount = (f"{money(terms['amount_minor'], currency)}, paid once by the builder to the originator through an Agora "
              "Deal Card" if terms.get("amount_minor") else "none")
    lines = [
        "AGORA IDEA AGREEMENT (template v2, not lawyer-reviewed)",
        f"Idea: \"{title}\" ({f'sealed fingerprint {sealed}, ' if sealed else ''}seal {seal_id}).",
        "1. The originator reveals the full idea to the builder after both have signed.",
        "2. The builder uses the idea only to build the product or work discussed, and keeps it confidential.",
        share,
        f"4. Credit: {credit}.",
        f"5. One-off payment: {amount}.",
        "6. No equity, shares, options or other securities are granted or promised.",
        "7. This agreement is not exclusive: the originator may make agreements with other builders.",
        ("8. The builder may ask once for an automatic comparison of the idea with their own earlier work. An AI model "
         "in a closed session reads both and answers only yes, no or cannot say; the texts are erased after it."),
        ("9. Ideas alone are generally not legally protectable; this agreement is a contract between the two "
         "signers, its enforceability depends on their jurisdictions, and Agora is not a party, does not hold "
         "funds and does not give legal advice."),
    ]
    if terms.get("note"):
        lines.append(f"Note agreed by both: {terms['note']}")
    return "\n".join(lines)


def agreement_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()

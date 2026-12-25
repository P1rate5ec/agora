"""The currencies a wallet may use through the routes, with their exponents (minor units per major unit = 10**exp)."""
from __future__ import annotations

from agora.core.errors import BadRequest

EXPONENT: dict[str, int] = {"USD": 2, "CAD": 2, "EUR": 2, "GBP": 2, "AUD": 2, "NZD": 2, "CHF": 2, "SEK": 2, "NOK": 2,
                            "DKK": 2, "JPY": 0, "BTC": 8, "SATS": 0}
CRYPTO = frozenset({"BTC", "SATS"})
OFFERED = ("USD", "CAD", "EUR", "GBP")  # what the web form offers; the others stay valid for API callers

# The smallest hosted checkout the card partner accepts is about half a dollar; a smaller shortfall is rounded up to
# it (the rest stays in the wallet). Zero-decimal currencies need their own figure.
_MIN = {"JPY": 100, "SEK": 500, "NOK": 500, "DKK": 500, "BTC": 1_000, "SATS": 1_000}
MAX_TOPUP_MINOR = 1_000_000  # 10,000.00 in a 2-decimal currency: larger amounts need partner KYC flows


def clean(currency: str) -> str:
    c = (currency or "").strip().upper()
    if c not in EXPONENT:
        raise BadRequest("this currency is not supported")
    return c


def min_topup(currency: str) -> int:
    return _MIN.get(currency.upper(), 50)


def format_minor(amount_minor: int, currency: str) -> str:
    """'12.50 USD' (exact, no floats)."""
    exp = EXPONENT.get(currency.upper(), 2)
    sign, n = ("-" if amount_minor < 0 else ""), abs(int(amount_minor))
    if exp == 0:
        return f"{sign}{n:,} {currency}"
    whole, frac = divmod(n, 10**exp)
    return f"{sign}{whole:,}.{frac:0{exp}d} {currency}"

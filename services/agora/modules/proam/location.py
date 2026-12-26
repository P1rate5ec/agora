"""Keeps an amateur's location coarse: the region field, every free-text field, data field names and links.

A safety net, not a guarantee: it cannot see inside a linked file (photos often carry GPS data).
"""
from __future__ import annotations

import re
from urllib.parse import unquote

_NUM = r"[-+]?\d{1,3}\.\d"
PATTERNS = tuple(re.compile(p, f) for p, f in (
    (_NUM + r"{2,}\s*[,;/ ]\s*" + _NUM + r"{2,}", 0),  # decimal pair
    (r"\b(?:lat|latitude|lon|lng|long\.|longitude)\b\s*[:=]?\s*[-+]?\d{1,3}\.\d", re.IGNORECASE),
    (r"\d{1,3}\.\d+\s*°?\s*[NS]\b\W{0,3}\d{1,3}\.\d+\s*°?\s*[EW]\b", 0),
    (r"\b[NS]\s?\d{1,2}\.\d{2,}\W{0,3}[EW]\s?\d{1,3}\.\d{2,}", 0),
    (r"\d{1,3}\s*°[\d\s'’′\"″.]{0,14}[NSEW]\b", 0),  # degrees minutes seconds with a hemisphere
    (r"\bgeo:\s*[-+]?\d", re.IGNORECASE),
    (r"\b[23456789CFGHJMPQRVWX]{4,8}\+[23456789CFGHJMPQRVWX]{2,3}\b", 0),  # plus code
    (r"///\s?\w+\.\w+\.\w+", 0),  # three word address
    (r"\b\d{1,5}[a-z]?,?\s+(?:[\w'’-]+\s+){1,3}(?:street|avenue|road|boulevard|crescent)\b", re.IGNORECASE),
    (r"\b\d{1,5}[A-Za-z]?,?\s+(?:[A-Z][\w'’-]+\s+){1,3}(?:St|Ave|Rd|Dr|Drive|Lane|Blvd|Court|Way|Place)\b", 0),
    (r"\b[ABCEGHJ-NPRSTVXY]\d[A-Z][ -]?\d[A-Z]\d\b", 0),  # Canadian postal code
    (r"\b[A-Z]{1,2}\d[A-Z\d]? \d[ABD-HJLNP-UW-Z]{2}\b", 0),  # British postcode
))
MAP_LINK = re.compile(r"(maps\.google\.|google\.[a-z.]+/maps|goo\.gl/maps|maps\.app\.goo\.gl|maps\.apple\.com|openstreetmap\.org|"
                      r"//osm\.org|what3words\.com|//w3w\.co|plus\.codes|bing\.com/maps|waze\.com|"
                      r"[?&#](?:lat|lon|lng|latitude|longitude|ll|gps|coords?)=|@[-+]?\d{1,3}\.\d+,[-+]?\d)", re.IGNORECASE)
_LETTER = r"[^\W\d_]"
REGION_CODE = re.compile(r"[A-Za-z]{2}-[A-Za-z0-9]{1,3}")
REGION_NAME = re.compile(rf"{_LETTER}(?:{_LETTER}|[ ,'’.()-]){{1,38}}")
STREET_WORDS = re.compile(r"\b(street|avenue|road|boulevard|lane|crescent|drive|apartment|apt|unit|suite)\b", re.IGNORECASE)
COORD_TOKENS = ("lat", "lon", "lng", "latitude", "longitude", "coordinates", "coords", "coordinate", "gps", "address",
                "geolocation", "geotag", "postcode", "zipcode", "zip")
COARSE = "give only a country, province, state or city, never coordinates, a map link or an address"


def has_location(text: str) -> bool:
    """True when the text holds something that pins a place down more closely than a region."""
    decoded = unquote(unquote(text))
    return any(p.search(decoded) for p in PATTERNS) or bool(MAP_LINK.search(decoded))


def is_location_name(name: str) -> bool:
    """A data field (or metadata key) that asks for, or carries, an exact place."""
    words = re.split(r"[^a-z]+", re.sub(r"([a-z])([A-Z])", r"\1 \2", name).lower())
    return any(w in COORD_TOKENS or w.startswith(("latitude", "longitude", "geoloc", "gps")) for w in words if w)


def region_problem(region: str) -> str | None:
    if not region or REGION_CODE.fullmatch(region):
        return None
    if (not REGION_NAME.fullmatch(region) or region.count(",") > 2 or STREET_WORDS.search(region)
            or re.search(r"\w\.\w+\.\w", region) or has_location(region)):
        return "region must be a coarse place such as 'CA-ON' or 'Ontario': " + COARSE
    return None

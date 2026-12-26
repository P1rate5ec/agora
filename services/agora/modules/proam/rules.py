"""Safety check for requests (hazards, human subjects, protected species, law), the data-format schema, tiers.

The keyword check is a safety net: it errs towards sending a request to a person.
"""
from __future__ import annotations

import math
import re
from typing import Any

from agora.core.errors import BadRequest

from .location import COARSE, has_location, is_location_name, region_problem

HAZARD = re.compile(r"\b(toxic|toxins?|poison\w*|venom\w*|cyanide|explosives?|explosion|rocket\w*|gunpowder|pyrotechnic\w*|"
                    r"radioactiv\w*|x-rays?|uranium|pathogen\w*|bacteri\w*|culturing|bio-?hazard\w*|corrosive|acids?|"
                    r"flammable|high[- ]voltage|mains|mercury|asbestos|lead solder|chlorine|laser class (?:3b?|4)|"
                    r"class (?:3b|4) lasers?|high[- ]power(?:ed)? lasers?|pesticides?|firearms?|ammunition|drones?|uavs?|"
                    r"thin ice|cliffs?|scuba|chemical synthesis|solar (?:observ\w*|filter)|observ\w* the sun)\b", re.IGNORECASE)
HUMAN = re.compile(r"\b(human subjects?|participants?|volunteers? (?:will|to)|survey(?:ing)? (?:people|residents|students)|"
                   r"blood|saliva|urine|dna|interview(?:ing|s)?|questionnaires?|patients?|children|minors|students|"
                   r"biometric\w*|medical|heart rate|clinical|faces?|passers-?by|neighbou?rs|licen[cs]e plates?|"
                   r"(?:record|photograph|film)\w* people)\b", re.IGNORECASE)
SPECIES = re.compile(r"\b(endangered|protected species|threatened|species at risk|at-risk species|rare species|red[- ]listed|"
                     r"nests?|nesting|breeding|dens?|roosts?|hibernat\w*|spotted owl|sea turtles?|turtle eggs|raptors?|"
                     r"eagles?|falcons?|playback call\w*|handl(?:e|ing) (?:wildlife|animals?)|trap(?:s|ping)?|"
                     r"captur(?:e|ing) (?:wild )?animals?|collect\w* specimens?)\b", re.IGNORECASE)
LAW = re.compile(r"\b(decrypt\w*|intercept\w*|eavesdrop\w*|police (?:radio|scanner)|trespass\w*|private property|"
                 r"without (?:consent|permission)|jamm(?:er|ing))\b", re.IGNORECASE)

EQUIPMENT_KINDS = ("telescope", "microscope", "3d_printer", "sdr", "weather_station", "electronics_bench", "camera",
                   "audio_recorder", "other")
REQUEST_KINDS = ("observation", "build", "data_collection", "field_recording")
CREDIT_TYPES = ("acknowledgement", "co_authorship", "assists", "paid")
#: The module that gives each kind of credit; while it is off, that credit cannot be promised.
CREDIT_NEEDS = {"co_authorship": "ledger", "assists": "assists", "paid": "escrow"}
CURRENCIES = ("USD", "EUR", "GBP")  # what the sandbox escrow accepts for a card deal
FIELD_TYPES = ("number", "integer", "string", "boolean", "enum")
FIELD_NAME = re.compile(r"[^\W\d_](?:[\w ().%/°-]){0,59}")
MAX_FIELDS = 30
MAX_PAY_MINOR = 1_000_000


def safety_reasons(text: str, hazards: bool, human: bool, species: bool) -> list[str]:
    reasons: list[str] = []
    if hazards or HAZARD.search(text):
        reasons.append("hazards")
    if human or HUMAN.search(text):
        reasons.append("human_subjects")
    if species or SPECIES.search(text):
        reasons.append("protected_species")
    if LAW.search(text):
        reasons.append("privacy_or_law")
    from agora.modules.moderation import api as mod

    ok, why = mod.check_text(text)
    if not ok:
        reasons.append("moderation:" + ",".join(why)[:80])
    return reasons


def clean_text(*texts: str) -> None:
    """Refuse text that the content filter refuses (notes between members)."""
    from agora.modules.moderation import api as mod

    for t in texts:
        if t:
            ok, why = mod.check_text(t)
            if not ok:
                from agora.modules.moderation.api import plain_reasons

                raise BadRequest("text not allowed: " + plain_reasons(why))


def coarse_text(*texts: str) -> None:
    """Refuse an amateur's text that would give away where exactly they are."""
    if any(t and has_location(t) for t in texts):
        raise BadRequest("this looks like a precise location; " + COARSE)


def _finite(v: Any) -> bool:
    return isinstance(v, int | float) and not isinstance(v, bool) and math.isfinite(v)


def data_format(raw: Any) -> dict:
    """Validate and normalise `{fields: {name: {type, required, values, min, max, unit}}, order: [name]}`.
    `order` keeps the rows in the order the researcher wrote them (JSONB does not keep object key order)."""
    fields = raw.get("fields") if isinstance(raw, dict) else None
    if not isinstance(fields, dict) or not fields:
        raise BadRequest("data_format.fields is required (the exact metadata to return)")
    if len(fields) > MAX_FIELDS:
        raise BadRequest(f"at most {MAX_FIELDS} data fields")
    out: dict[str, dict] = {}
    for name, spec in fields.items():
        if not FIELD_NAME.fullmatch(name):
            raise BadRequest(f"'{name[:60]}' is not a usable field name (letters, digits and spaces, up to 60)")
        if is_location_name(name) or has_location(name):
            raise BadRequest(f"'{name}' asks for a precise location; ask for 'region' instead")
        if not isinstance(spec, dict) or spec.get("type", "string") not in FIELD_TYPES:
            raise BadRequest(f"{name}: type must be one of {FIELD_TYPES}")
        t = spec.get("type", "string")
        field: dict[str, Any] = {"type": t, "required": bool(spec.get("required", True))}
        if t == "enum":
            values = spec.get("values")
            if not (isinstance(values, list) and 1 <= len(values) <= 30
                    and all(isinstance(v, str) and 0 < len(v) <= 60 for v in values)):
                raise BadRequest(f"{name}: give between 1 and 30 choices of up to 60 characters")
            field["values"] = list(dict.fromkeys(values))
        if t in ("number", "integer"):
            for bound in ("min", "max"):
                if spec.get(bound) is not None:
                    if not _finite(spec[bound]):
                        raise BadRequest(f"{name}: {bound} must be a number")
                    field[bound] = spec[bound]
            if "min" in field and "max" in field and field["min"] > field["max"]:
                raise BadRequest(f"{name}: the minimum is above the maximum")
        if spec.get("unit"):
            field["unit"] = str(spec["unit"])[:20]
        out[name] = field
    order = raw.get("order")
    order = [n for n in order if n in out] if isinstance(order, list) else []
    return {"fields": out, "order": list(dict.fromkeys([*order, *out]))}


def _value_error(name: str, spec: dict, v: Any) -> str | None:
    t = spec.get("type", "string")
    if t in ("number", "integer"):
        if not _finite(v) or (t == "integer" and not float(v).is_integer()):
            return f"{name}: expected {'a whole number' if t == 'integer' else 'a number'}"
        if ("min" in spec and v < spec["min"]) or ("max" in spec and v > spec["max"]):
            return f"{name}: out of range"
    elif t == "string" and not (isinstance(v, str) and len(v) <= 500):
        return f"{name}: expected text of up to 500 characters"
    elif t == "boolean" and not isinstance(v, bool):
        return f"{name}: expected yes or no"
    elif t == "enum" and v not in spec.get("values", []):
        return f"{name}: must be one of {', '.join(spec.get('values', []))}"
    return None


def check_metadata(fmt: dict, meta: dict[str, Any]) -> list[str]:
    """Only the fields the researcher asked for (plus a coarse `region`) are stored."""
    fields = (fmt or {}).get("fields", {})
    errs: list[str] = []
    for k, v in meta.items():
        if is_location_name(k):
            errs.append(f"{k[:60]}: precise locations are not accepted; give a coarse 'region'")
        elif k not in fields and k != "region":
            errs.append(f"{k[:60]}: not one of the fields that were asked for")
        if isinstance(v, str) and has_location(v):
            errs.append(f"{k[:60]}: looks like a precise location; {COARSE}")
    for name, spec in fields.items():
        v = meta.get(name)
        if v is None or v == "":
            if spec.get("required", True):
                errs.append(f"missing {name}")
        elif e := _value_error(name, spec, v):
            errs.append(e)
    region = meta.get("region")
    if region is not None:
        if not isinstance(region, str):
            errs.append("region: expected text")
        elif p := region_problem(region):
            errs.append(p)
    return errs


def tier_for(accepted: int) -> str:
    return "trusted" if accepted >= 15 else "regular" if accepted >= 5 else "contributor" if accepted >= 1 else "newcomer"

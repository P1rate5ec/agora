"""The builder's parts (data/catalogue.json) and checks that a saved avatar only uses parts the member unlocked."""
from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from agora.core.errors import BadRequest

_FILE = Path(__file__).parent / "data" / "catalogue.json"


@lru_cache
def catalogue() -> dict[str, Any]:
    data = json.loads(_FILE.read_text())
    for slot in data["slots"]:
        if data["default"].get(slot["id"]) not in {o["id"] for o in slot["options"]}:
            raise ValueError(f"avatar default for {slot['id']} is not one of its options")
    return data


def default_spec() -> dict[str, str]:
    return dict(catalogue()["default"])


def seeded_default(user_id: str) -> dict[str, str]:
    """Like Reddit's random starter avatars: a member who never opened the builder still gets their own look,
    picked from their id (stable, no data about them). Skin uses the two fantasy tones so nobody is assigned a
    human skin colour they did not choose."""
    h = hashlib.sha256(user_id.encode()).digest()
    pick = {"bg": ["dusk", "violet", "sunset", "ember", "moss", "sky"], "skin": ["lilac", "mint"],
            "hair": ["none", "short", "buzz", "long", "bun", "curly"],
            "hair_color": ["black", "brown", "violet", "pink", "green", "grey"],
            "top": ["tee", "hoodie", "sweater", "collar"], "top_color": ["violet", "pink", "orange", "green", "white"]}
    out = default_spec()
    for i, (slot, options) in enumerate(pick.items()):
        out[slot] = options[h[i] % len(options)]
    if out["bg"] == "violet" and out["top_color"] == "violet":
        out["top_color"] = "white"
    return out


def view(step: int) -> dict[str, Any]:
    """The catalogue with `locked` set per option for a member at rank `step`."""
    slots = []
    for slot in catalogue()["slots"]:
        opts = [{**o, "locked": int(o.get("min_step", 1)) > step} for o in slot["options"]]
        slots.append({"id": slot["id"], "label": slot["label"], "options": opts})
    return {"slots": slots, "default": default_spec()}


def validate(spec: dict[str, Any], step: int, base: dict[str, str] | None = None) -> dict[str, str]:
    """A complete spec (missing slots keep `base`, else the default). Unknown or locked options are refused."""
    if not isinstance(spec, dict):
        raise BadRequest("spec must be an object")
    slots = {s["id"]: s for s in catalogue()["slots"]}
    unknown = set(spec) - set(slots)
    if unknown:
        raise BadRequest("unknown avatar part: " + ", ".join(sorted(unknown)))
    out = dict(base) if base else default_spec()
    for sid, value in spec.items():
        opt = next((o for o in slots[sid]["options"] if o["id"] == value), None)
        if opt is None:
            raise BadRequest(f"unknown option for {sid}")
        if int(opt.get("min_step", 1)) > step:
            raise BadRequest(f"{opt['label']} unlocks at a higher rank")
        out[sid] = str(value)
    return out


def clean(spec: dict[str, Any] | None, user_id: str | None = None) -> dict[str, str]:
    """A stored spec made safe to show: anything no longer in the catalogue falls back to the default (the member's
    seeded starter look when `user_id` is given)."""
    out = seeded_default(user_id) if user_id else default_spec()
    slots = {s["id"]: {o["id"] for o in s["options"]} for s in catalogue()["slots"]}
    for sid, value in (spec or {}).items():
        if sid in slots and value in slots[sid]:
            out[sid] = value
    return out

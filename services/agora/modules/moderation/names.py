"""Names people choose for themselves, their groups, communities and AI agents: nobody may look like Agora or its
staff (that two names look the same: profile.api.name_skeleton). The check reads look-alike letters, digits and invisible
characters the way a person sees them (textfold.py)."""
from __future__ import annotations

import re

from agora.core.errors import BadRequest

from . import textfold

_ROLES = ("staff", "support", "supports", "team", "official", "admin", "admins", "administrator", "administrators", "moderator",
          "moderators", "moderation", "security", "helpdesk", "help", "billing", "verification", "verified", "system")
_ALONE = frozenset({"agora", "agora app", "agora group", "admin", "administrator", "administrators", "moderator", "moderators", "staff", "support", "official",
                    "support team", "security team", "moderation team", "official support", "customer support", "help desk", "system"})
_DIRECTION = re.compile("[\u200b\u200e\u200f\u202a-\u202e\u2060-\u2069\ufeff]")  # invisible, or turns the reading direction
_SPACED = re.compile(r"\b(?:[a-z] ){2,}[a-z]\b")


def _readings(name: str) -> list[str]:
    """How the name reads: words only, single spaced; "a g o r a" as one word."""
    out = []
    for text in textfold.loose(textfold.lookalike(textfold.plain(name))):
        words = " ".join(re.findall(r"[^\W_]+", text))
        out.append(_SPACED.sub(lambda m: m.group().replace(" ", ""), words))
    return out


def claims_agora(name: str) -> bool:
    """The name says it speaks for Agora ("Agora Support", "Аgоrа team", "Moderator"). A group about Agora is fine."""
    for text in _readings(name):
        words = text.split()
        if text in _ALONE or ("agora" in words and any(w in _ROLES for w in words)):
            return True
        if any(w.startswith("agora") and w.removeprefix("agora") in _ROLES for w in words):
            return True
    return False


def check_name(name: str) -> str:
    """The name without invisible characters, or 400 when it poses as Agora or its staff."""
    clean = " ".join(_DIRECTION.sub("", name).split())
    if not clean or not textfold.visible(clean).strip():
        raise BadRequest("write a name that people can read")
    if claims_agora(clean):
        raise BadRequest("choose another name: this one looks like it comes from Agora or its staff")
    return clean

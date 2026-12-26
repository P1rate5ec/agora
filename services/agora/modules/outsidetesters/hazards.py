"""The exclusion policy: Outside Testers is for correctness testing only. Hazardous biological, chemical,
radiological, nuclear, explosive and offensive-cyber work is out, in programmes, questions, answers and findings.
A word screen is a backstop, not a classifier: it is deliberately broad, and a false alarm only asks for other words."""
from __future__ import annotations

import re
import unicodedata

from agora.core.errors import BadRequest

_HAZARD = re.compile(
    r"\b(pathogens?|toxins?|nerve[ -]?(agents?|gas(es)?)|bio[ -]?weapons?|biological (weapons?|agents?|warfare)|"
    r"chemical (weapons?|agents?|warfare)|chemical, biological|cbrne?|radiological|dirty bombs?|"
    r"nuclear (weapons?|devices?|bombs?|warheads?)|fissile|enrichment|weapons?[ -]grade|synthesis routes?|"
    r"gain[ -]of[ -]function|sarin|novichok|tabun|soman|ricin|botulinum|anthrax|smallpox|variola|"
    r"explosives?|detonators?|precursor chemicals?|(working )?exploit (chains?|code|development|kits?)|working exploits?|malware|"
    r"ransomware|spyware|rootkits?|botnets?|shell ?code|keyloggers?|zero[ -]?days?|0[ -]?days?|privilege escalation|"
    r"remote code execution)\b", re.IGNORECASE)
REFUSAL = ("hazardous biological, chemical, radiological, nuclear, explosive or offensive-cyber content is out of "
           "scope for Outside Testers; report correctness issues only")
_INVISIBLE = re.compile(r"[\u00ad\u200b-\u200f\u2060-\u2064\ufeff]")
_LOOKALIKE = str.maketrans({"\u0430": "a", "\u0435": "e", "\u043e": "o", "\u0440": "p", "\u0441": "c", "\u0445": "x",
                            "\u0443": "y", "\u0456": "i", "\u03bf": "o", "\u03b1": "a", "\u03b5": "e", "\u03b9": "i",
                            "_": " ", "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-", "\u2014": "-"})


def _normal(text: str) -> str:
    """Undo the cheap ways around a word list: invisible characters, look-alike letters, accents, odd spacing."""
    t = _INVISIBLE.sub("", unicodedata.normalize("NFKD", text))
    t = "".join(c for c in t if not unicodedata.combining(c)).translate(_LOOKALIKE)
    return re.sub(r"\s+", " ", t)


def hazard_reasons(text: str) -> list[str]:
    return sorted({m.group(0).lower() for m in _HAZARD.finditer(_normal(text))})


def refuse_hazards(*texts: str) -> None:
    if hazard_reasons("\n".join(t for t in texts if t)):
        raise BadRequest(REFUSAL)

"""Does the text signal tell related from unrelated short profiles in many languages?

`python -m agora.modules.matching.evaluation multilingual`. Data: the invented profiles of multilingual_data.py, so this
is a check of the word rules, not a measure of match quality. Within one language, the two people of a topic are a
related pair and all other pairs are unrelated. Per language:
- related / unrelated: mean similarity of those pairs, and the highest unrelated one;
- auc: how often a related pair scores above an unrelated one (0.5 = chance, ties count half);
- first: for how many of the twelve people the other person of their topic is the nearest.

Two systems: `now` (the active embedder and the text matching builds) and `ascii-words`, the word rules used before
(a-z and 0-9 only, field names in the text), kept here as the yardstick."""
from __future__ import annotations

import itertools
import re
from collections.abc import Callable
from typing import Any

from agora.core import embeddings
from agora.core.db import cosine

from ..textsim import says_enough
from .multilingual_data import PROFILES

_ASCII_WORD = re.compile(r"[a-z0-9][a-z0-9\-\+]*")
Embed = Callable[[str], list[float] | None]


def ascii_words(text: str) -> list[str]:
    """The word rules before every script was covered; `tokenize` must agree with them on ASCII text."""
    return [t for t in _ASCII_WORD.findall(text.lower()) if t not in embeddings._STOP and len(t) > 1]


class AsciiWordEmbedder(embeddings.HashingEmbedder):
    def words(self, text: str) -> list[str]:
        return ascii_words(text)


def embed_now(text: str) -> list[float] | None:
    return embeddings.embed_one(text) if says_enough(text) else None


def embed_ascii(text: str) -> list[float] | None:
    return AsciiWordEmbedder().embed([f"bio: {text}\ngoals: collaborator\nlanguages: en"])[0]


SYSTEMS: dict[str, Embed] = {"ascii-words": embed_ascii, "now": embed_now}


def score_language(profiles: list[tuple[str, str]], embed: Embed) -> dict[str, float]:
    people = [(topic, embed(text)) for topic, pair in enumerate(profiles) for text in pair]
    sims = {(i, j): cosine(a, b) if a and b else 0.0
            for (i, (_, a)), (j, (_, b)) in itertools.combinations(enumerate(people), 2)}
    related = [s for (i, j), s in sims.items() if people[i][0] == people[j][0]]
    unrelated = [s for (i, j), s in sims.items() if people[i][0] != people[j][0]]
    wins = sum((r > u) + 0.5 * (r == u) for r in related for u in unrelated)

    def twin_is_first(i: int) -> bool:
        of = {j: sims[min(i, j), max(i, j)] for j in range(len(people)) if j != i}
        twin = next(j for j in of if people[j][0] == people[i][0])
        return all(of[twin] > s for j, s in of.items() if j != twin)

    return {"related": sum(related) / len(related), "unrelated": sum(unrelated) / len(unrelated),
            "unrelated_max": max(unrelated), "auc": wins / (len(related) * len(unrelated)),
            "first": sum(map(twin_is_first, range(len(people)))) / len(people)}


def evaluate_languages() -> dict[str, dict[str, dict[str, float]]]:
    return {lang: {name: score_language(profiles, embed) for name, embed in SYSTEMS.items()}
            for lang, profiles in PROFILES.items()}


def render(result: dict[str, dict[str, dict[str, Any]]]) -> str:
    lines = ["| language | system | related | unrelated (max) | auc | twin first |", "|---|---|---|---|---|---|"]
    for lang, systems in result.items():
        lines += [f"| {lang} | {name} | {m['related']:.2f} | {m['unrelated']:.2f} ({m['unrelated_max']:.2f}) | {m['auc']:.2f} | "
                  f"{m['first']:.2f} |" for name, m in systems.items()]
    return "\n".join(lines)

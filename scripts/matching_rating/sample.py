"""An invented research community, for trying the kit. Nobody in it exists."""
from __future__ import annotations

import random
from typing import Any

AREAS: dict[str, dict[str, list[str]]] = {
    "Ecology": {
        "topics": ["pollinator decline", "soil food webs", "urban wildlife", "river restoration"],
        "methods": ["field surveys", "occupancy models", "environmental dna", "remote sensing"],
    },
    "Statistics": {
        "topics": ["causal inference", "small sample methods", "spatial statistics", "measurement error"],
        "methods": ["bayesian models", "mixed models", "bootstrap methods", "occupancy models"],
    },
    "Public Health": {
        "topics": ["heat exposure", "vaccine uptake", "air quality", "sleep and shift work"],
        "methods": ["cohort studies", "interviews", "causal diagrams", "mixed models"],
    },
    "Materials Science": {
        "topics": ["battery recycling", "low carbon cement", "membrane filtration", "biodegradable polymers"],
        "methods": ["x-ray diffraction", "molecular dynamics", "life cycle assessment", "remote sensing"],
    },
}
STAGES = ["phd_student", "postdoc", "researcher", "professor"]
VERBS = ["Measuring", "Modelling", "Comparing", "Rethinking", "Tracking", "Testing"]
ENDINGS = ["across seasons", "with sparse data", "in city settings", "over ten years", "at small scales",
           "under field conditions"]


def _work(rng: random.Random, area: str, topic: str, authors: list[str]) -> dict[str, Any]:
    method = rng.choice(AREAS[area]["methods"])
    return {"title": f"{rng.choice(VERBS)} {topic} {rng.choice(ENDINGS)}",
            "abstract": f"We study {topic} using {method}. The results concern {rng.choice(AREAS[area]['topics'])}.",
            "year": rng.randint(2019, 2025), "topics": [{"name": topic, "field": area}], "coauthor_keys": authors}


def build(seed: int = 3, per_area: int = 18, raters: int = 18) -> dict[str, Any]:
    rng = random.Random(seed)
    people: list[dict[str, Any]] = []
    areas = list(AREAS)
    for n in range(per_area * len(areas)):
        area = areas[n % len(areas)]
        info = AREAS[area]
        topics = rng.sample(info["topics"], 2)
        methods = rng.sample(info["methods"], 2)
        key = f"synthetic:A{n:04d}"
        # Outside collaborators, shared between members: what the co-author list is built from. A few per area;
        # one in five also works with somebody outside their area.
        outside = [f"synthetic:X-{area[:3]}-{i}" for i in rng.sample(range(7), 2)]
        if rng.random() < 0.2:
            outside.append(f"synthetic:X-shared-{rng.randrange(6)}")
        works = [_work(rng, area, topics[i % 2], [key, outside[i % len(outside)]]) for i in range(rng.randint(3, 6))]
        wanted = rng.choice(AREAS[rng.choice(areas)]["methods"])
        number = n + 1
        people.append({
            "id": f"s{number:03d}", "name": f"Sample Person {number:02d}", "basis": "public", "keys": [key],
            "career_stage": rng.choice(STAGES), "affiliation": f"Example Institute {rng.randint(1, 9)}",
            "bio": f"I work on {topics[0]} and {topics[1]}, mostly with {methods[0]}.",
            "fields": [area], "topics": topics, "methods": methods,
            "open_questions": [f"Could {wanted} help us understand {topics[0]}?"], "works": works,
        })
    for p in rng.sample(people, raters):
        p.update(rater=True, basis="consented", may_be_shown=True)
    return {"meta": {"synthetic": True, "seed": seed}, "people": people}

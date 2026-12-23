"""TEST-ONLY synthetic research community for `devseed.py` (matching README, "Test seeding").

Everything here is invented and deterministic (seeded RNG per member): author keys look like `synthetic:A0001`, titles
come from templates over a few hard-science topics, nobody and nothing is a real person or paper. Pure functions, no
database, no network.

Graph for N >= 5 members (viewer = member 0). Roles, and what a correct network ranking does with each for the viewer:
- `colleague`  published with the viewer (each lists the other's ORCID-shaped key) and shares a co-author with them:
               must be set aside (shelf `known_colleague`), never a fresh suggestion.
- `bridge`     shares TWO co-authors (S0001, S0002) with the viewer, never published with them, other subfield:
               top of the network shelf (`periphery_contact`).
- `weak`       shares ONE co-author (S0001), other field: on the network shelf, below the bridge.
- `text`       same topic as the viewer, no shared co-author: text shelf (`same_shelf`), above `unrelated`.
- `unrelated`  other field, no shared co-author: text shelf, low.
Members 6.. alternate `text` / `unrelated` with their own co-author pools.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field

SEED = "agora-devseed-v1"
MIN_MEMBERS, MAX_MEMBERS = 5, 12
ORCID_PREFIX = "0000-9999-"  # a range ORCID has not issued; the check digit is computed, so the iD is well formed
KEY_PREFIX = "synthetic:"
ROLES = ("viewer", "colleague", "bridge", "text", "unrelated", "weak")

# cluster -> vocabulary for titles and abstracts
CLUSTERS: dict[str, dict[str, list[str]]] = {
    "qubits": {
        "field": ["Condensed matter physics"], "topics": ["superconducting qubits", "quantum coherence"],
        "methods": ["microwave spectroscopy", "Bayesian inference"],
        "phenomena": ["qubit dephasing", "energy relaxation", "two-level-system loss", "charge noise"],
        "systems": ["transmon circuits", "niobium resonators", "aluminium junctions", "tunable couplers"],
        "claims": ["coherence times scale with the surface participation ratio", "loss is dominated by interface defects"],
    },
    "codes": {
        "field": ["Quantum information science"], "topics": ["quantum error correction", "stabilizer codes"],
        "methods": ["numerical simulation", "Bayesian inference"],
        "phenomena": ["logical error rates", "syndrome extraction", "decoder latency", "leakage errors"],
        "systems": ["surface codes", "small-distance lattices", "repetition codes", "bosonic encodings"],
        "claims": ["thresholds improve when correlated noise is modelled", "decoders can be made fast enough for real time"],
    },
    "eddies": {
        "field": ["Oceanography"], "topics": ["mesoscale eddies", "ocean circulation"],
        "methods": ["satellite altimetry", "numerical simulation"],
        "phenomena": ["eddy kinetic energy", "heat transport", "vortex decay", "boundary-current separation"],
        "systems": ["the Southern Ocean", "western boundary currents", "idealised channel models", "coastal shelves"],
        "claims": ["eddy heat flux grows with mean shear", "resolution below the Rossby radius changes the budget"],
    },
    "folding": {
        "field": ["Biophysics"], "topics": ["protein folding", "molecular dynamics"],
        "methods": ["molecular dynamics", "free-energy calculation"],
        "phenomena": ["folding kinetics", "transition-path times", "misfolding", "ligand unbinding"],
        "systems": ["small globular proteins", "membrane peptides", "coarse-grained chains", "chaperone complexes"],
        "claims": ["folding barriers are lower than ensemble estimates suggest", "rare intermediates dominate the pathway"],
    },
}
TITLES = ("{m} of {p} in {s}", "{p} in {s}: evidence from {m}", "Scaling of {p} in {s}", "{s} and {p}: a {m} study",
          "Measuring {p} with {m}")
ABSTRACTS = (("We study {p} in {s} using {m}. We find that {c}. The synthetic data in this record were generated for "
              "software testing only."),
             "Using {m}, we characterise {p} across {s}. Our results indicate that {c}. This text is invented test data.")
# member role -> (cluster, career stage); fillers pick by position
ROLE_CLUSTER = {"viewer": "qubits", "colleague": "qubits", "bridge": "codes", "text": "qubits", "unrelated": "eddies",
                "weak": "folding"}
STAGES = {"viewer": "postdoc", "colleague": "faculty", "bridge": "phd", "text": "postdoc", "unrelated": "faculty",
          "weak": "phd"}


def synthetic_orcid(index: int) -> str:
    """Member `index` (0..999) -> a well-formed ORCID iD in an unissued range (checksum ISO 7064 mod 11-2)."""
    digits = "".join(c for c in ORCID_PREFIX if c.isdigit()) + f"{index:07d}"  # 8 + 7 digits
    total = 0
    for ch in digits:
        total = (total + int(ch)) * 2
    result = (12 - total % 11) % 11
    d = digits + ("X" if result == 10 else str(result))
    return f"{d[:4]}-{d[4:8]}-{d[8:12]}-{d[12:]}"


def author(n: int) -> str:
    return f"{KEY_PREFIX}A{n:04d}"


@dataclass
class Member:
    index: int
    role: str
    orcid: str
    profile: dict
    works: list[dict] = field(default_factory=list)


def roles_for(n: int) -> list[str]:
    fixed = list(ROLES)[:n]
    return fixed + ["text" if (i % 2 == 0) else "unrelated" for i in range(len(fixed), n)]


def _coauthors(role: str, index: int, orcids: list[str]) -> list[list[str]]:
    """The co-author lists of this member's works (each also lists the member's own key, like OpenAlex does)."""
    own = orcids[index]
    s = author
    if role == "viewer":
        return [[own, s(1), s(2)], [own, s(1), s(2), s(3)], [own, orcids[1], s(1)], [own, orcids[1], s(2), s(4)], [own, s(2), s(5)]]
    if role == "colleague":
        return [[own, orcids[0], s(1)], [own, orcids[0], s(3), s(4)], [own, s(3), s(6)], [own, orcids[0], s(4)]]
    if role == "bridge":
        return [[own, s(1), s(2), s(10)], [own, s(1), s(2), s(11)], [own, s(10), s(11), s(12)], [own, s(1), s(2)]]
    if role == "weak":
        return [[own, s(1), s(40)], [own, s(40), s(41)], [own, s(41), s(42)], [own, s(1), s(42)]]
    base = 20 if role == "text" else 30
    if index >= 6:  # own pool per extra member, disjoint from everything above
        base = 100 + 10 * index
    return [[own, s(base), s(base + 1)], [own, s(base + 1), s(base + 2)], [own, s(base), s(base + 2)], [own, s(base + 3)]]


def _works(member_index: int, role: str, cluster: str, lists: list[list[str]]) -> list[dict]:
    rng = random.Random(f"{SEED}:{member_index}:{role}")
    v = CLUSTERS[cluster]
    out = []
    for n, keys in enumerate(lists):
        m, p, s, c = (rng.choice(v[k]) for k in ("methods", "phenomena", "systems", "claims"))
        title = rng.choice(TITLES).format(m=m.capitalize(), p=p, s=s)
        title = title[0].upper() + title[1:] + f" ({n + 1})"
        out.append({
            "external_id": f"{KEY_PREFIX}W{member_index:02d}{n:02d}", "title": title,
            "abstract": rng.choice(ABSTRACTS).format(m=m, p=p, s=s, c=c), "year": 2015 + rng.randrange(10),
            "topics": [{"name": t, "field": v["field"][0]} for t in v["topics"]], "coauthor_keys": list(keys),
            "cited_by_count": rng.randrange(40), "doi": None})
    return out


def build(n: int) -> list[Member]:
    """The community for `n` accounts (MIN_MEMBERS..MAX_MEMBERS). Same `n` -> identical result, every time."""
    if not MIN_MEMBERS <= n <= MAX_MEMBERS:
        raise ValueError(f"the community needs {MIN_MEMBERS} to {MAX_MEMBERS} accounts, got {n}")
    roles = roles_for(n)
    orcids = [synthetic_orcid(i) for i in range(n)]
    members = []
    for i, role in enumerate(roles):
        cluster = ROLE_CLUSTER[role] if i < len(ROLES) else ("qubits" if role == "text" else ("eddies", "folding")[i % 2])
        v = CLUSTERS[cluster]
        profile = {"bio": f"Synthetic test member {i} working on {v['topics'][0]}. Invented for software testing.",
                   "fields": list(v["field"]), "methods": list(v["methods"]), "topics": list(v["topics"]),
                   "career_stage": STAGES.get(role, "postdoc"), "goals": ["collaborator"], "languages": ["en"],
                   "open_questions": [f"How does {v['phenomena'][0]} depend on {v['systems'][0]}?"],
                   "visibility": {k: "public" for k in ("bio", "fields", "methods", "topics", "goals", "open_questions")}}
        members.append(Member(i, role, orcids[i], profile, _works(i, role, cluster, _coauthors(role, i, orcids))))
    return members

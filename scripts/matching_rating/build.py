"""Pool the arms into one blind list per rater and write the pages, the private answer key and the send list."""
from __future__ import annotations

import json
import random
import statistics
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from . import rule
from .page import render
from .profiles import Community, Person

REPO = Path(__file__).resolve().parents[2]
CONSENT_VERSION = 1
KEY_NAME = "PRIVATE_answer_key.json"


class BuildError(ValueError):
    pass


def place_items(candidates: list[str], repeats: int, rng: random.Random) -> list[tuple[str, int | None]]:
    """Shuffled candidates plus second showings, as (candidate, position of the first showing or None). A second
    showing comes well after the first."""
    order = list(candidates)
    rng.shuffle(order)
    n = len(order)
    seq: list[tuple[str, int | None]] = [(c, None) for c in order]
    early = max(1, n // 2)
    chosen = rng.sample(range(early), min(repeats, early)) if n >= 4 else []
    gap = max(4, n // 3)
    for first in chosen:
        lowest = min(len(seq), max(first + gap, early))
        seq.insert(rng.randint(lowest, len(seq)), (order[first], first))
    return seq


def card(p: Person) -> dict[str, Any]:
    """What a rater sees about a person. The same for every arm: no reason, score, rank or co-author information."""
    works = sorted(p.works, key=lambda w: (-(w["year"] if isinstance(w["year"], int) else 0), w["title"]))
    out: dict[str, Any] = {
        "name": p.name, "career_stage": p.text["career_stage"].replace("_", " "),
        "affiliation": p.text["affiliation"], "bio": p.text["bio"][:700],
        "fields": p.lists["fields"][:6], "topics": p.lists["topics"][:8], "methods": p.lists["methods"][:8],
        "open_questions": [q[:300] for q in p.lists["open_questions"][:3]],
        "works": [{"title": w["title"][:220], "year": w["year"] if isinstance(w["year"], int) else None}
                  for w in works[:5] if w["title"]],
    }
    if not out["topics"]:  # public author records often have topics on papers only
        seen = dict.fromkeys(t["name"] for w in works for t in w["topics"] if t["name"])
        out["topics"] = list(seen)[:8]
    return {k: v for k, v in out.items() if v}


def _check_output(out: Path, synthetic: bool) -> None:
    if not synthetic and out.resolve().is_relative_to(REPO):
        raise BuildError("real people's data must stay out of the repository: choose an --out folder outside it")
    if (out / KEY_NAME).exists():
        raise BuildError(f"{out} already holds a kit; a new one would not match pages already sent. Use a new folder")


def overlaps_from_key(key: dict[str, Any]) -> dict[str, float]:
    """For each pair of arms, the average share of the first one's people who are also in the second one's list."""
    out = {}
    for a, b in (*rule.PRIMARY, *rule.SECONDARY):
        rows = [r["arm_lists"] for r in key["raters"].values()]
        shares = [len(set(x[a]) & set(x[b])) / len(x[a]) for x in rows if x[a]]
        out[f"{a}/{b}"] = round(statistics.fmean(shares), 2) if shares else 0.0
    return out


def build(c: Community, out: Path, delete_by: date, contact: str, per_arm: int = 6, repeats: int = 4,
          seed: int | None = None, today: date | None = None) -> dict[str, Any]:
    """Returns a summary with warnings; writes `out/pages/`, the key and the send list."""
    _check_output(out, c.synthetic)
    if delete_by <= (today or datetime.now(UTC).date()):
        raise BuildError("--delete-by must be a future date")
    if not contact.strip():
        raise BuildError("--contact is needed: raters must know whom to ask")
    seed = seed if seed is not None else random.SystemRandom().randrange(1, 2**31)
    from .arms import build_lists  # needs the services package; the analysis does not

    lists = build_lists(c, per_arm, seed)
    rng = random.Random(f"{seed}:pages")
    kit_id = f"kit-{rng.getrandbits(48):012x}"
    order = sorted(lists)
    rng.shuffle(order)  # rater codes do not follow the order of the profiles file
    raters: dict[str, Any] = {}
    pages: dict[str, str] = {}
    warnings: list[str] = []
    for n, rid in enumerate(order, 1):
        code = f"R{n:02d}"
        got = lists[rid]
        candidates = sorted({p for arm in got.lists.values() for p in arm})
        if not candidates:
            warnings.append(f"{code}: nobody to show (empty profile, or everyone is already known). No page made.")
            continue
        items: list[dict[str, Any]] = []
        shown: list[dict[str, Any]] = []
        firsts: dict[str, str] = {}
        for cand, repeat in place_items(candidates, repeats, rng):
            item_id = f"i{rng.getrandbits(40):010x}"
            items.append({"item_id": item_id, "candidate": cand,
                          "arms": [a for a in rule.ARMS if cand in got.lists[a]],
                          "repeat_of": firsts.get(cand) if repeat is not None else None})
            firsts.setdefault(cand, item_id)
            shown.append({"id": item_id, "person": card(c.people[cand])})
        raters[code] = {"person": rid, "ranker": got.ranker, "pool": got.pool, "arm_lists": got.lists, "items": items}
        pages[code] = render({"kit_id": kit_id, "rater": code, "delete_by": delete_by.isoformat(),
                              "contact": contact.strip(), "consent_version": CONSENT_VERSION, "items": shown})
        for arm in rule.ARMS:
            if len(got.lists[arm]) < rule.MIN_ITEMS:
                warnings.append(f"{code}: \"{rule.ARM_NAMES[arm]}\" has only {len(got.lists[arm])} people, "
                                f"so it will not count for this rater")
        if got.ranker == "classic":
            warnings.append(f"{code}: no author identity (\"keys\"), so current defaults fall back to the ranking "
                            "without co-authors")
        if got.pool < 4 * per_arm:
            warnings.append(f"{code}: only {got.pool} people to choose from; the four lists will overlap heavily")
    if len(pages) < rule.MIN_RATERS:
        warnings.append(f"{len(pages)} raters: the decision rule needs at least {rule.MIN_RATERS}. "
                        "Aim for 15 to 20.")
    key = {"kit_id": kit_id, "created_at": datetime.now(UTC).isoformat(timespec="seconds"), "seed": seed,
           "synthetic": c.synthetic, "delete_by": delete_by.isoformat(), "rule_version": rule.RULE_VERSION,
           "rule_fingerprint": rule.fingerprint(), "consent_version": CONSENT_VERSION,
           "names": {pid: p.name for pid, p in c.people.items()}, "raters": raters}
    (out / "pages").mkdir(parents=True, exist_ok=True)
    (out / "results").mkdir(exist_ok=True)
    for code, html in pages.items():
        (out / "pages" / f"rating-{code}.html").write_text(html, encoding="utf-8")
    (out / KEY_NAME).write_text(json.dumps(key, indent=1, ensure_ascii=False), encoding="utf-8")
    send = "".join(f"{code}\t{c.people[r['person']].name}\tpages/rating-{code}.html\n" for code, r in raters.items())
    (out / "PRIVATE_send_list.txt").write_text(send, encoding="utf-8")
    counts = [len(r["items"]) for r in raters.values()]
    return {"kit_id": kit_id, "pages": len(pages), "items_per_page": [min(counts), max(counts)] if counts else [0, 0],
            "overlap_between_arms": overlaps_from_key(key), "warnings": warnings}

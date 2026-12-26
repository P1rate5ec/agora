"""Read the output of the replay plugin: `python -m tests.authz.replay_report /tmp/replay.jsonl [persona ...]`.

Lists, per persona, the object routes that answered 2xx to somebody who did not make the object (SAME = the very answer the
owner got; `changed` = tables whose rows changed), then server errors, then routes that answer differently for an
object that exists and one that does not. A person decides which of these are meant to be: a public question is
readable by all, a private one is not."""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

PEOPLE = ("anon", "stranger", "blocked", "agent", "groupmate", "admin")


def report(rows: list[dict[str, Any]], people: tuple[str, ...] = PEOPLE) -> list[str]:
    out = [f"{len(rows)} tries, {len({r['route'] for r in rows})} routes, {dict(Counter(r['status'] for r in rows))}"]
    for who in people:
        best: dict[str, dict[str, Any]] = {}
        for r in rows:
            if r["who"] == who and r["status"] < 300 and ("{" in r["route"] or r["query_or_body_ids"]):
                old = best.get(r["route"])
                if old is None or (r["same"], r["shared_ids"]) > (old["same"], old["shared_ids"]):
                    best[r["route"]] = r
        out.append(f"== {who}: {len(best)}")
        out += [f"{k} {r['status']}{' SAME' if r['same'] else ''} ids={r['shared_ids']} changed={r['touched']} new={r['added']} "
                f"{' '.join(r['body'].split())[:110]}" for k, r in sorted(best.items())]
    out.append("== server errors")
    out += sorted({f"{r['route']} as {r['who']}: {r.get('error') or r.get('body', '')[:150]}" for r in rows if r["status"] >= 500})
    out.append("== tells an existing object from an unknown one")
    seen = {r["route"]: r for r in rows if "ghost" in r and (r["ghost"], r.get("ghost_body")) != (r["status"], r["body"][:300])}
    out += [f"{k}: {r['status']} {r['body'][:90]} | unknown: {r['ghost']} {r.get('ghost_body', '')[:90]}" for k, r in sorted(seen.items())]
    return out


if __name__ == "__main__":
    lines = Path(sys.argv[1]).read_text(encoding="utf-8").splitlines()
    print("\n".join(report([json.loads(x) for x in lines], tuple(sys.argv[2:]) or PEOPLE)))

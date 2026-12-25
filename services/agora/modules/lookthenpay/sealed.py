"""SealedGround: the Look Then Pay room on Neutral Ground's container provider.

`check` gets the opened file in memory and runs `check_job.py` as a one-shot sealed job (`neutralground.api.sealed_job`:
file read-only at /in/a, no network, read-only root, non-root, limits; the job's own staged copy is destroyed when it
ends). Only `results.json` ({claim id: bool}) comes back, and anything that is not exactly the listed ids with booleans
counts as every claim failing. This module itself never writes the opened file to disk.
Not confidential computing: whoever operates the Agora host can read the file while it is being checked.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import check_job

JOB_SOURCE = Path(check_job.__file__).read_text(encoding="utf-8")


@dataclass
class SealedGround:
    timeout_s: int = 300

    def check(self, session_id: str, data: bytes, assertions: list[dict], db: Any = None) -> dict[str, bool]:
        """`db`: the caller's session, so the Ground's "execution" kill-switch check reuses its transaction."""
        from agora.modules.neutralground import api as ng_api

        ids = [str(a["id"]) for a in assertions]
        cmd = ["python", "-I", "-c", JOB_SOURCE, json.dumps(assertions), "/in/a/artifact", "/out"]
        res = ng_api.sealed_job({"a": {"artifact": data}}, cmd, purpose="lookthenpay", timeout_s=self.timeout_s, db=db)
        try:
            raw = json.loads(res["outputs"]["results.json"]) if res["status"] == "succeeded" else None
        except (KeyError, ValueError):
            raw = None
        if (not isinstance(raw, dict) or set(raw) != set(ids) or set(res["outputs"]) != {"results.json"}
                or not all(isinstance(v, bool) for v in raw.values())):
            return dict.fromkeys(ids, False)
        return {i: raw[i] for i in ids}

    def wipe(self, session_id: str) -> dict:
        return {"session_id": session_id, "wiped": True}  # the job destroyed its own copy; held.py holds the package

#!/usr/bin/env python3
"""The API for web/e2e/discovery.live.mjs: the normal app plus a paper index that knows the walk's made-up DOIs
(without it a dev server knows no paper at all, so no Front Desk can be opened). Dev only, loopback only.

    AGORA_...=... discovery_api.py <port>
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "services"))


def main() -> None:
    import uvicorn
    from agora.core.config import get_settings
    from agora.modules.integrations.clients_more import FakeClient, set_client

    class MadeUpPapers(FakeClient):
        def lookup_doi(self, doi: str) -> dict[str, Any] | None:
            if not doi.lower().startswith("10.5555/walk."):
                return None
            label = doi.rsplit(".", 1)[-1]
            return {"title": f"How soil fungi move carbon, study {label}", "doi": doi, "year": 2025, "url": None,
                    "abstract": "We study soil fungi and carbon flux with isotope labelling in a made-up meadow.",
                    "authors": ["Ada Walk", "Fay Walk"]}

    if get_settings().env not in ("dev", "test"):
        raise SystemExit("dev only")
    set_client("crossref", MadeUpPapers())
    uvicorn.run("agora.main:app", host="127.0.0.1", port=int(sys.argv[1]))


if __name__ == "__main__":
    main()

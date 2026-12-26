"""Run the API for a load test: the normal app and server, with slow in-process stand-ins for the chat and feed engines.

    PYTHONPATH=services:scripts/load AGORA_ENV=dev AGORA_DEV_AUTH=1 AGORA_FEATURES_ENABLED=launch \\
      AGORA_DATABASE_URL=postgresql+psycopg://... python scripts/load/serve.py --port 21180 --workers 1
"""
from __future__ import annotations

import argparse
import os

import uvicorn


def app():
    import engines

    from agora.main import create_app

    built = create_app()
    if not os.environ.get("AGORA_ZULIP_URL"):
        engines.install()
    return built


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--workers", type=int, default=1)
    a = ap.parse_args()
    uvicorn.run("serve:app", factory=True, host="127.0.0.1", port=a.port, workers=a.workers, access_log=False,
                log_level="warning")

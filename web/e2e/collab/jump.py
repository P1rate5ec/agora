"""What a live walk cannot do on a screen: let days pass, and act as another module. Uses AGORA_DATABASE_URL.

    jump.py deposit <id> <days>                         one day at a time, the hourly job after each
    jump.py spend <agent_id> <minor> <purpose> <who>    what a paying module asks before an agent's payment
Only for a throwaway database (dev sign-in on)."""
from __future__ import annotations

import json
import os
import sys
from datetime import timedelta

from agora.core import db as core_db
from agora.core.ids import utcnow
from agora.main import load_modules

load_modules()


def deposit(s, deposit_id: str, days: str) -> list[dict]:
    """Everything stored about this deposit happened a day earlier; then the clock looks at it. Other deposits stay."""
    from agora.modules.ifwevanish import api
    from agora.modules.ifwevanish.models import IwvDeposit

    done = []
    for n in range(1, int(days) + 1):
        d = s.get(IwvDeposit, deposit_id, populate_existing=True)
        for col in ("created_at", "last_heartbeat_at", "challenge_until", "cancel_at", "warned_at", "hold_until"):
            if getattr(d, col) is not None:
                setattr(d, col, getattr(d, col) - timedelta(days=1))
        d.last_checked_at = utcnow() - timedelta(hours=1)  # the hourly job kept running: no gap
        s.commit()
        done += [{**a, "day": n} for a in api.check_heartbeats(s) if a["deposit_id"] == deposit_id]
        s.commit()
    s.refresh(d)
    return [*done, {"state": d.state}]


def spend(s, agent_id: str, minor: str, purpose: str, who: str) -> dict:
    from agora.modules.passport import api

    out = api.authorize_spend(s, agent_id, int(minor), purpose, who)
    s.commit()
    return out


if __name__ == "__main__":
    if os.environ.get("AGORA_DEV_AUTH") != "1":
        raise SystemExit("only for a dev server")
    with core_db.session_factory()() as session:
        print(json.dumps({"deposit": deposit, "spend": spend}[sys.argv[1]](session, *sys.argv[2:])))

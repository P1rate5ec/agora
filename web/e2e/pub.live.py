"""Database helper of pub.live.mjs (local throwaway database only): members and groups. Everything publishing itself does is
driven through the screens, never here.

  python pub.live.py seed RUN        -> JSON {people: {key: {id, name}}, group, other}
  python pub.live.py overdue ID      -> moves the due date of one review invitation 20 days into the past
  python pub.live.py remind          -> runs the daily review reminder job
"""
from __future__ import annotations

import json
import sys
from datetime import timedelta

from agora.core.db import session_factory
from agora.core.ids import utcnow

PEOPLE = {"ada": "Ada Winter", "alan": "Alan Summer", "mere": "Mere Autumn", "eve": "Eve Other", "rita": "Rita Reader",
          "ron": "Ron Quiet", "chief": "Cleo Chief", "handler": "Hana Handler", "board": "Boris Board", "out": "Otto Outside",
          "admin": "Ama Admin"}


def seed(db, run: str) -> dict:
    from agora.core.groups import create_group
    from agora.core.models import User
    from agora.modules.matching import api as matching
    from agora.modules.profile.models import Profile

    people: dict[str, dict[str, str]] = {}
    for key, name in PEOPLE.items():
        full = f"{name} {run}"
        u = User(display_name=full, email=f"{key}.{run}@example.org", adult_confirmed=True, age_checked=True,
                 is_admin=key == "admin", orcid="0000-0002-1825-0097" if key == "ada" else None,
                 zulip_user_id=f"z{key}{run}", mastodon_account_id=f"m{key}{run}")
        db.add(u)
        db.flush()
        vis = {f: "public" for f in ("display_name", "bio", "fields", "methods", "topics")}
        db.add(Profile(user_id=u.id, display_name=full, bio=f"{name} studies tides.", fields=["Oceanography"], methods=["Modelling"],
                       topics=["tides"], career_stage="faculty", visibility=vis))
        db.flush()
        matching.refresh_fingerprint(db, u.id)
        people[key] = {"id": u.id, "name": full}
    ids = {k: v["id"] for k, v in people.items()}
    group = create_group(db, f"Tide Lab {run}", ids["ada"], [ids["alan"], ids["mere"]])
    other = create_group(db, f"Other Lab {run}", ids["eve"], [])
    return {"people": people, "group": {"id": group.id, "name": group.name}, "other": {"id": other.id, "name": other.name}}


def main(argv: list[str]) -> None:
    from agora.main import load_modules

    load_modules()
    with session_factory()() as db:
        out: dict = {"ok": True}
        if argv[0] == "seed":
            out = seed(db, argv[1])
        elif argv[0] == "overdue":
            from agora.modules.publishing.models import PubInvitation

            db.get(PubInvitation, argv[1]).due_at = utcnow() - timedelta(days=20)
        elif argv[0] == "remind":
            from agora.modules.publishing.review import send_reminders

            out = {"sent": send_reminders(db)}
        else:
            raise SystemExit("unknown command")
        db.commit()
        print(json.dumps(out))


if __name__ == "__main__":
    main(sys.argv[1:])

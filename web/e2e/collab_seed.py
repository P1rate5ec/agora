"""Made-up members and groups for web/e2e/collab.live.mjs (scripts/live_collab.sh). Only for an empty throwaway database."""
from __future__ import annotations

from datetime import timedelta

from agora.core import db as core_db
from agora.core.ids import utcnow
from agora.core.models import Group, GroupMember, User
from agora.main import load_modules

load_modules()
from agora.modules.profile.models import Profile  # noqa: E402
from agora.modules.requests.models import Connection  # noqa: E402

PEOPLE = {"u_ada": "Ada Live", "u_bea": "Bea Live", "u_cy": "Cy Live", "u_dee": "Dee Live", "u_eli": "Eli Live"}
GROUPS = {"g_ada": ("Ada soil lab", ["u_ada", "u_dee"]), "g_bea": ("Bea reef lab", ["u_bea"]), "g_cy": ("Cy soil lab", ["u_cy"]),
          "g_eli": ("Eli soil lab", ["u_eli"])}


def main() -> None:
    s = core_db.session_factory()()
    if s.query(User).count():
        raise SystemExit("not an empty database: refusing to seed")
    old = utcnow() - timedelta(days=60)
    for uid, name in PEOPLE.items():
        s.add(User(id=uid, display_name=name, email=f"{uid}@example.org", adult_confirmed=True, age_checked=True, created_at=old))
    s.add(User(id="u_scout", display_name="Scout", is_agent=True, owner_user_id="u_ada", adult_confirmed=False, created_at=old))
    s.flush()
    for gid, (name, members) in GROUPS.items():
        s.add(Group(id=gid, name=name, description="soil drought microbes field study", created_by=members[0], kind="study",
                    created_at=old, meta={"visibility": "public", "topics": ["soil", "drought"]}))
        s.flush()
        for uid in members:
            s.add(GroupMember(group_id=gid, user_id=uid, role="admin" if uid == members[0] else "member", joined_at=old))
    ids = list(PEOPLE)
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            s.add(Connection(user_a=a, user_b=b))
    for uid, name in PEOPLE.items():
        s.add(Profile(user_id=uid, display_name=name, fields=["Ecology"], methods=["Fieldwork"], topics=["soil"]))
    s.commit()
    print("seeded")


if __name__ == "__main__":
    main()

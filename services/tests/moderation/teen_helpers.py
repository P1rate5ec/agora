"""Test helper: a group that counts for the rule for younger members (moderation/teen.py, third-pass audit N2).

A third person hosts the group, the adult is already a member, the younger member joins by their own join request and
has been there longer than the minimum time."""
from datetime import timedelta

from agora.core import groups as core
from agora.modules.groups import api as gapi


def chosen_group(db, make_user, adult, kid, hours: int = 73, kind: str = "study"):
    host = make_user("Host")
    g = core.create_group(db, "Lab", host.id, [adult.id], kind=kind)
    gapi.record_origin(db, g.id, host.id, "created", host.id, True)
    gapi.record_origin(db, g.id, adult.id, "direct", host.id, False)
    m = core.add_member(db, g.id, kid.id)
    gapi.record_origin(db, g.id, kid.id, "join_request", host.id, True)
    m.joined_at = m.joined_at - timedelta(hours=hours)
    core.membership(db, g.id, adult.id).joined_at = m.joined_at - timedelta(hours=1)
    db.commit()
    return g

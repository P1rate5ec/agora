"""Account deletion and data export over every table of this module."""
from sqlalchemy import String

from agora.core import events
from agora.modules.publishing import api
from agora.modules.publishing import journals as jm
from agora.modules.publishing import models as m
from tests.publishing.helpers import Api, invite_and_accept, reviewed


def _delete(db, uid):
    for h in events.handlers_for("user.deleted"):
        if h.__module__.startswith("agora.modules.publishing"):
            h(db, {"type": "user.deleted", "user_id": uid})
            break
    else:
        raise AssertionError("publishing does not listen to user.deleted")
    from agora.core.models import User

    db.get(User, uid).status = "deleted"
    db.commit()
    db.expire_all()


def _traces(db, uid) -> list[str]:
    """Every column of every publishing table that still holds the account id."""
    out = []
    for cls in m.Base.registry.mappers:
        t = cls.local_table
        if not t.name.startswith("publishing_"):
            continue
        for row in db.execute(t.select()).mappings():
            out += [f"{t.name}.{c}" for c, v in row.items() if v is not None and uid in str(v)]
    assert String  # tables are read raw, so new columns are covered too
    return out


def test_author_reviewer_and_editor_leave_no_account_id(client, db, posted, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_FLAG_JOURNALS", "1")
    ada, alan = Api(client, posted.a1), Api(client, posted.a2)
    rev, waiting, chief = (Api(client, make_user(n)) for n in ("Rev", "Waiting", "Chief"))
    rv = reviewed(ada, rev, posted.mid)
    ada.post(f"/reviews/{rv['id']}/responses", 201, text="Thanks")
    ada.post(f"/manuscripts/{posted.mid}/invitations", 201, reviewer_id=waiting.user.id)
    admin = Api(client, make_user("Admin"), "admin")
    j = admin.post("/journals", 201, name="J", field="x", policies=dict.fromkeys(jm.POLICY_KEYS, "Written."))["id"]
    admin.post(f"/journals/{j}/board", 201, user_id=chief.user.id, role="editor_in_chief")
    chief.post(f"/journals/{j}/board/answer", 204, accept=True)
    db.add(m.PubCoiLog(manuscript_id=posted.mid, user_id=chief.user.id, role="editor", reason="x"))
    db.commit()
    for u in (posted.a1, rev.user, waiting.user, chief.user, admin.user):
        _delete(db, u.id)
        assert _traces(db, u.id) == [], u.display_name
    view = alan.get(f"/manuscripts/{posted.mid}")
    assert [a["name"] for a in view["authors"]] == ["Ada Lovelace", "Alan Turing"]  # the printed names stay on a posted paper
    seen = alan.get(f"/manuscripts/{posted.mid}/reviews")[0]
    assert seen["summary"] == "Sound work." and seen["reviewer_name"] == "Former member"
    assert seen["responses"][0]["author_name"] == "Former member"
    # the paper is not stuck: the remaining author can go on alone
    alan.post(f"/manuscripts/{posted.mid}/close-round")
    alan.post(f"/manuscripts/{posted.mid}/revision", 201, content="# v2")
    alan.post(f"/manuscripts/{posted.mid}/authors/confirm")
    assert alan.post(f"/manuscripts/{posted.mid}/preprint", 201)["doi"]


def test_leaving_a_draft(client, db, world):
    ada, alan = Api(client, world.a1), Api(client, world.a2)
    mid = ada.post("/manuscripts", 201, group_id=world.g.id, title="T", abstract="A", content="x")["id"]
    ada.post(f"/manuscripts/{mid}/authors/sync", manual=[{"user_id": world.a1.id}, {"user_id": world.a2.id}])
    ada.post(f"/manuscripts/{mid}/ready")
    alan.post(f"/manuscripts/{mid}/authors/confirm")
    _delete(db, world.a1.id)
    view = alan.get(f"/manuscripts/{mid}")
    assert view["status"] == "draft" and [a["name"] for a in view["authors"]] == ["Alan Turing"]
    assert not view["authors"][0]["confirmed"]


def test_a_draft_nobody_can_reach_is_removed(client, db, make_user):
    from agora.core import groups

    solo = make_user("Solo")
    g = groups.create_group(db, "Alone", solo.id, [])
    db.commit()
    Api(client, solo).post("/manuscripts", 201, group_id=g.id, title="T", content="x")
    _delete(db, solo.id)
    assert db.query(m.PubManuscript).count() == db.query(m.PubVersion).count() == 0


def test_export_has_everything_of_mine_and_nothing_of_others(client, db, posted, make_user):
    ada, rev, other = Api(client, posted.a1), Api(client, make_user("Rev")), Api(client, make_user("Other"))
    iid = invite_and_accept(ada, rev, posted.mid, anonymous=True)
    rev.put(f"/invitations/{iid}/draft", summary="unfinished words")
    oid = invite_and_accept(ada, other, posted.mid, anonymous=True)
    other.post(f"/invitations/{oid}/review", 201, recommendation="minor", summary="Somebody else's words")
    mine = api.export_user_data(db, rev.user.id)
    assert mine["invitations"][0]["draft"]["summary"] == "unfinished words" and mine["manuscripts"] == []
    author = api.export_user_data(db, posted.a1.id)
    assert author["versions_written"][0]["content"].startswith("# A study") and author["deposits_made"][0]["doi"]
    assert "Somebody else's words" not in str(author) and rev.user.id not in str(author)

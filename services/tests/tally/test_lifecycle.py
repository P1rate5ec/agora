"""Account deletion, export and bans; groups that close, empty or turn AI off."""
from sqlalchemy import func, select

from agora.core import events
from agora.core import groups as cg
from agora.modules.account import service as account
from agora.modules.groups import service as groups
from agora.modules.tally import api
from agora.modules.tally.models import (
    TallyAnswer,
    TallyDelivery,
    TallyGroupIndex,
    TallyGroupSettings,
    TallyNote,
    TallyQuestion,
    TallyResponder,
)
from tests.conftest import auth

from .helpers import COUNT, ask, inbox, respond, view, world


def _n(db, model):
    db.expire_all()
    return db.scalar(select(func.count()).select_from(model))


def test_export_and_delete(client, db, make_user):
    asker, members, gids = world(db, make_user, n=2)
    qid = ask(client, db, asker)
    cg.add_member(db, gids[0], make_user("Stays").id)
    client.post(f"/v1/tally/groups/{gids[0]}/notes", json={"text": "by member 0"}, headers=auth(members[0]))
    respond(client, members[0], gids[0], **COUNT)
    mod = account.collect_export(db, asker.id)["modules"]["tally"]
    assert mod["questions"][0]["id"] == qid and mod["notes"] == []
    assert api.export_user_data(db, members[0].id)["notes"][0]["text"] == "by member 0"

    events.publish(db, "user.deleted", {"user_id": members[0].id})
    db.commit()
    assert _n(db, TallyNote) == 0 and _n(db, TallyResponder) == 0
    assert _n(db, TallyAnswer) == 1  # belongs to nobody; the tally stays right
    events.publish(db, "user.deleted", {"user_id": asker.id})
    db.commit()
    assert [_n(db, m) for m in (TallyQuestion, TallyDelivery, TallyAnswer)] == [0, 0, 0]


def test_banned_asker_stops_reaching_groups(client, db, make_user):
    asker, members, gids = world(db, make_user, n=1)
    ask(client, db, asker)
    events.publish(db, "user.banned", {"user_id": asker.id})
    db.commit()
    assert inbox(client, members[0], gids[0]) == []
    assert db.scalars(select(TallyQuestion)).one().status == "closed"


def test_archived_group_and_last_member(client, db, make_user):
    asker, members, gids = world(db, make_user, n=2)
    qid = ask(client, db, asker)
    did = inbox(client, members[0], gids[0])[0]["id"]
    from agora.core.models import Group

    groups.archive(db, db.get(Group, gids[0]))
    db.commit()
    assert inbox(client, members[0], gids[0]) == []
    assert client.post(f"/v1/tally/inbox/{did}/respond", json=COUNT, headers=auth(members[0])).status_code == 404
    assert client.post(f"/v1/tally/groups/{gids[0]}/notes", json={"text": "x"}, headers=auth(members[0])).status_code == 409
    client.post(f"/v1/tally/groups/{gids[1]}/notes", json={"text": "x"}, headers=auth(members[1]))
    client.put(f"/v1/tally/groups/{gids[1]}/settings", json={"topics": ["x"]}, headers=auth(members[1]))
    cg.remove_member(db, gids[1], members[1].id)
    db.commit()
    for model in (TallyDelivery, TallyNote, TallyGroupSettings):
        assert _n(db, model) == 0
    assert gids[1] not in db.scalars(select(TallyGroupIndex.group_id)).all()
    assert view(client, asker, qid)["state"] == "waiting"


def test_turning_ai_off_removes_drafts(client, db, make_user):
    asker, members, gids = world(db, make_user, n=1)
    ask(client, db, asker)
    d = db.scalars(select(TallyDelivery)).one()
    d.ai_draft = "draft"
    from agora.core.models import Group

    db.get(Group, gids[0]).ai_policy = "humans_only"
    events.publish(db, "group.ai_policy_changed", {"group_id": gids[0], "ai_policy": "humans_only"})
    db.commit()
    assert inbox(client, members[0], gids[0])[0]["ai_draft"] is None


def test_raw_answers_go_on_time_while_the_module_is_off(client, db, make_user, monkeypatch):
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import func, select

    from agora import jobs
    from agora.core import release
    from agora.modules.tally.models import TallyAnswer, TallyQuestion
    from tests.tally import helpers as t

    asker, members, gids = t.world(db, make_user)
    qid = t.ask(client, db, asker)
    t.respond(client, members[0], gids[0], **t.COUNT)
    monkeypatch.setenv("AGORA_FEATURE_TALLY", "off")
    release.reload()
    try:
        job = next(j for j in jobs.all_jobs() if j.name == "tally.purge_expired")
        assert release.job_allowed(job) and not release.job_allowed(next(j for j in jobs.all_jobs() if j.name == "tally.tick"))
        count = select(func.count()).select_from(TallyAnswer)
        job.run(db, datetime.now(UTC) + timedelta(days=2))
        assert db.execute(count).scalar_one() == 1 and db.get(TallyQuestion, qid).status == "open"  # not over yet
        job.run(db, datetime.now(UTC) + timedelta(days=40))
        assert db.execute(count).scalar_one() == 0 and db.get(TallyQuestion, qid).status != "open"
    finally:
        monkeypatch.undo()
        release.reload()

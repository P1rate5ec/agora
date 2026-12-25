"""Probing, who decides, names only on agreement, blocks, privacy, deals off."""
from datetime import timedelta

import pytest

from agora.core import events
from agora.core import groups as cg
from agora.core.ids import utcnow
from agora.modules.datafinder import privacy, search, service
from agora.modules.datafinder.models import DataCard, DataHit, DataRequest, DataSearch
from agora.modules.moderation.models import Block
from tests.conftest import auth
from tests.datafinder.test_datafinder import CARD, _setup

Q = "zebrafish heart regeneration single-cell RNA-seq"


def _search(client, user, text=Q, **kw):
    r = client.post("/v1/datafinder/search", json={"text": text, **kw}, headers=auth(user))
    assert r.status_code == 200, r.text
    return r.json()


def _ask(client, user, ref, message="We could reuse this"):
    return client.post(f"/v1/datafinder/hits/{ref}/request", json={"message": message}, headers=auth(user))


def _inbox(client, user, gid):
    return client.get(f"/v1/datafinder/groups/{gid}/requests", headers=auth(user)).json()


def test_the_group_never_learns_who_asked_until_it_agrees(client, db, make_user):
    holder, searcher, gid = _setup(client, db, make_user)
    searcher.display_name = "Searcher Person"
    db.commit()
    _ask(client, searcher, _search(client, searcher)["datasets"][0]["ref"])
    row = _inbox(client, holder, gid)[0]
    assert row["searcher"] is None and searcher.id not in str(row) and "Searcher Person" not in str(row)
    assert searcher.id not in str(client.get("/v1/notifications", headers=auth(holder)).json())
    done = client.post(f"/v1/datafinder/requests/{row['id']}/decide", json={"reveal": True}, headers=auth(holder)).json()
    assert done["searcher"]["display_name"] == "Searcher Person" and done["conversation_group_id"]


def test_conditions_stay_private_and_unsearchable_unless_the_group_shares_them(client, db, make_user):
    holder, searcher, gid = _setup(client, db, make_user)
    res = _search(client, searcher)
    assert res["datasets"][0]["conditions"] == []
    assert _search(client, searcher, "cryoinjury")["count"] == 0  # no confirmation of a rare detail
    client.post(f"/v1/datafinder/groups/{gid}/cards", headers=auth(holder),
                json={**CARD, "conditions": ["cryoinjury"], "share_conditions": True})
    shared = _search(client, searcher, "zebrafish cryoinjury single-cell RNA-seq")
    assert ["cryoinjury"] in [d["conditions"] for d in shared["datasets"]]


def test_filters_match_whole_words_only(client, db, make_user):
    _, searcher, _ = _setup(client, db, make_user)
    assert _search(client, searcher, organism="zebra")["count"] == 0
    assert _search(client, searcher, organism="Zebrafish")["count"] == 1


def test_enumeration_is_capped(client, db, make_user, monkeypatch):
    holder, searcher, gid = _setup(client, db, make_user)
    for _ in range(3):
        client.post(f"/v1/datafinder/groups/{gid}/cards", json=CARD, headers=auth(holder))
    monkeypatch.setattr(search, "NEW_DATASETS_PER_WEEK", 2)
    first, second = _search(client, searcher), _search(client, searcher)
    assert first["count"] == 2 and first["limited"] and second["count"] == 2
    assert {h.card_id for h in db.query(DataHit)}.__len__() == 2


def test_agents_cannot_search_or_ask(client, db, make_user):
    _, searcher, _ = _setup(client, db, make_user)
    bot = make_user("Bot", is_agent=True, owner_user_id=searcher.id)
    r = client.post("/v1/datafinder/search", json={"text": Q}, headers=auth(bot))
    assert r.status_code == 403


def test_asking_twice_looks_the_same_but_reaches_the_group_once(client, db, make_user):
    holder, searcher, gid = _setup(client, db, make_user)
    refs = [_search(client, searcher)["datasets"][0]["ref"] for _ in range(2)]
    first, second = _ask(client, searcher, refs[0]), _ask(client, searcher, refs[1])
    assert first.status_code == second.status_code == 200
    assert set(first.json()) == set(second.json()) and second.json()["status"] == "pending"
    assert len(_inbox(client, holder, gid)) == 1
    hidden = db.query(DataRequest).filter_by(quiet=True).one()
    r = client.post(f"/v1/datafinder/requests/{hidden.id}/decide", json={"reveal": True}, headers=auth(holder))
    assert r.status_code == 404


def test_only_an_admin_or_the_card_owner_decides(client, db, make_user):
    _holder, searcher, gid = _setup(client, db, make_user)
    member = make_user("member")
    cg.add_member(db, gid, member.id)
    db.commit()
    _ask(client, searcher, _search(client, searcher)["datasets"][0]["ref"])
    row = _inbox(client, member, gid)[0]
    assert not row["can_decide"]
    r = client.post(f"/v1/datafinder/requests/{row['id']}/decide", json={"reveal": True}, headers=auth(member))
    assert r.status_code == 403
    card = client.get(f"/v1/datafinder/groups/{gid}/cards", headers=auth(member)).json()[0]
    assert not card["can_remove"]
    assert client.delete(f"/v1/datafinder/cards/{card['id']}", headers=auth(member)).status_code == 403
    other_admin = make_user("elsewhere")
    cg.create_group(db, "Other", other_admin.id)
    db.commit()
    r = client.post(f"/v1/datafinder/requests/{row['id']}/decide", json={"reveal": True}, headers=auth(other_admin))
    assert r.status_code == 404


def test_block_after_asking_hides_the_request_and_refuses(client, db, make_user):
    holder, searcher, gid = _setup(client, db, make_user)
    _ask(client, searcher, _search(client, searcher)["datasets"][0]["ref"])
    rid = _inbox(client, holder, gid)[0]["id"]
    db.add(Block(blocker_id=searcher.id, blocked_id=holder.id))
    db.commit()
    assert _inbox(client, holder, gid) == []
    r = client.post(f"/v1/datafinder/requests/{rid}/decide", json={"reveal": True}, headers=auth(holder))
    assert r.status_code == 403
    assert _search(client, searcher)["count"] == 0


def test_withdraw_and_expiry(client, db, make_user):
    holder, searcher, _gid = _setup(client, db, make_user)
    rid = _ask(client, searcher, _search(client, searcher)["datasets"][0]["ref"]).json()["id"]
    assert client.post(f"/v1/datafinder/requests/{rid}/withdraw", headers=auth(holder)).status_code == 404
    assert client.post(f"/v1/datafinder/requests/{rid}/withdraw", headers=auth(searcher)).json()["status"] == "withdrawn"
    r = client.post(f"/v1/datafinder/requests/{rid}/decide", json={"reveal": True}, headers=auth(holder))
    assert r.status_code == 409
    rid2 = _ask(client, searcher, _search(client, searcher)["datasets"][0]["ref"]).json()["id"]
    assert privacy.expire_and_purge(db, utcnow() + timedelta(days=31)) >= 1
    db.commit()
    assert db.get(DataRequest, rid2).status == "expired" and db.query(DataSearch).count() == 0


def test_deal_is_refused_politely_while_escrow_is_off(client, db, make_user, monkeypatch):
    holder, searcher, gid = _setup(client, db, make_user)
    _ask(client, searcher, _search(client, searcher)["datasets"][0]["ref"])
    rid = _inbox(client, holder, gid)[0]["id"]
    client.post(f"/v1/datafinder/requests/{rid}/decide", json={"reveal": True}, headers=auth(holder))
    monkeypatch.setattr(service, "deals_available", lambda: False)
    assert _inbox(client, holder, gid)[0]["can_propose_deal"] is False
    r = client.post(f"/v1/datafinder/requests/{rid}/deal", json={"title": "Access", "amount_minor": 10},
                    headers=auth(holder))
    assert r.status_code == 409 and "switched off" in r.json()["detail"]
    assert client.get("/v1/datafinder/config", headers=auth(holder)).json()["deals"] is False


def test_export_and_delete_cover_every_table(client, db, make_user):
    holder, searcher, gid = _setup(client, db, make_user)
    _ask(client, searcher, _search(client, searcher)["datasets"][0]["ref"])
    mine = privacy.export_user_data(db, searcher.id)
    assert mine["searches"][0]["query"] == Q and mine["requests"]
    assert privacy.export_user_data(db, holder.id)["cards_added"]
    events.publish(db, "user.deleted", {"user_id": searcher.id})
    assert db.query(DataRequest).count() == db.query(DataSearch).count() == db.query(DataHit).count() == 0
    events.publish(db, "user.deleted", {"user_id": holder.id})
    card = db.query(DataCard).filter_by(group_id=gid).one()
    assert card.created_by == "" and card.active is False


def test_banned_searchers_requests_close_and_empty_groups_retire(client, db, make_user):
    holder, searcher, gid = _setup(client, db, make_user)
    rid = _ask(client, searcher, _search(client, searcher)["datasets"][0]["ref"]).json()["id"]
    events.publish(db, "user.banned", {"user_id": searcher.id})
    assert db.get(DataRequest, rid).status == "closed"
    cg.remove_member(db, gid, holder.id)
    assert db.query(DataCard).filter_by(group_id=gid).one().active is False


@pytest.mark.parametrize("path", ["/v1/datafinder/stats"])
def test_stats_are_staff_counts(client, db, make_user, path):
    _, searcher, _ = _setup(client, db, make_user)
    assert client.get(path, headers=auth(searcher)).status_code == 403
    body = client.get(path, headers=auth(searcher, "moderator")).json()
    assert body["listed_datasets"] == 2 and searcher.id not in str(body)

"""Idea Market, step by step for all three people: originator, scorer, builder. The sealed text must not appear
anywhere before both have signed."""
from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select

from agora.core.ids import utcnow
from agora.core.models import EventLog
from agora.modules.ideamarket import api, leak, matches, service, terms
from agora.modules.ideamarket.models import Idea, IdeaMatch, IdeaScore
from agora.modules.notifications.models import NotificationItem as Notification
from tests.conftest import auth

P = "/v1/ideamarket"
MARK = "ZEBRA-QUARTZ-7781"
SECRET = (f"{MARK}: coat the reverse osmosis membrane with a doped perovskite layer and pulse it at forty hertz "
          "so the salt never settles.")
BODY = {"title": "Cheaper desalination membrane", "teaser": "A coating trick that should halve fouling.",
        "full_text": SECRET, "fields": ["Chemistry"], "terms": {"amount_minor": 50_000, "currency": "EUR"}}


@pytest.fixture(autouse=True)
def _flag(monkeypatch):
    monkeypatch.setenv("AGORA_FLAG_IDEAMARKET", "1")


@pytest.fixture
def people(make_user):
    return make_user("Olga"), make_user("Bram"), make_user("Exa")


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


def safe(r):
    assert MARK not in r.text
    return ok(r)


def post(client, owner, **over):
    return ok(client.post(f"{P}/ideas", json={**BODY, "publish": True, "acknowledge_disclosure": True, **over}, headers=auth(owner)))


def interest(client, iid, user, pitch="I run a pilot line"):
    return client.post(f"{P}/ideas/{iid}/interest", json={"pitch": pitch}, headers=auth(user))


def act(client, mid, what, user, body=None):
    return client.post(f"{P}/matches/{mid}/{what}", json=body or {}, headers=auth(user))


def sign(client, mid, user):
    sha = ok(client.get(f"{P}/matches/{mid}", headers=auth(user)))["agreement_sha256"]
    return act(client, mid, "sign", user, {"agreement_sha256": sha})


def signed(client, owner, builder, **over):
    iid = post(client, owner, **over)["id"]
    mid = ok(interest(client, iid, builder))["id"]
    ok(act(client, mid, "accept", owner))
    ok(sign(client, mid, builder))
    ok(sign(client, mid, owner))
    return iid, mid


def kinds(db, user):
    return [n.kind for n in db.scalars(select(Notification).where(Notification.user_id == user.id))]


# --- the leak check ------------------------------------------------------------------------------------
def test_a_copied_passage_is_found_and_normal_words_are_not():
    assert leak.copied("We coat the reverse osmosis membrane with a doped layer, cheap", SECRET)
    assert leak.copied("Coat the REVERSE osmosis, membrane with a doped!", SECRET)  # case and punctuation do not hide it
    assert leak.copied("A coating trick for a reverse osmosis membrane", SECRET) is None
    assert leak.copied("", SECRET) is None
    assert leak.copied("把钙钛矿涂在膜上再用四十赫兹脉冲这样盐就不会沉积下来而且膜的寿命会更长成本也会更低",
                       "方法是把钙钛矿涂在膜上再用四十赫兹脉冲这样盐就不会沉积下来而且膜的寿命会更长成本也会更低。")


@pytest.mark.parametrize("over", [
    {"teaser": "Secret: coat the reverse osmosis membrane with a doped perovskite layer"},
    {"title": "coat the reverse osmosis membrane with a doped perovskite layer"},
    {"terms": {"note": "coat the reverse osmosis membrane with a doped perovskite layer"}},
])
def test_a_teaser_that_repeats_the_secret_needs_a_second_yes(client, make_user, over):
    owner = make_user()
    r = client.post(f"{P}/ideas", json={**BODY, **over}, headers=auth(owner))
    assert r.status_code == 409 and "perovskite" not in r.text
    assert post(client, owner, **over, confirm_public_overlap=True)["status"] == "sealed"


def test_the_leak_check_route_stores_nothing(client, db, make_user):
    owner = make_user()
    body = {"public": "coat the reverse osmosis membrane with a doped perovskite layer", "full_text": SECRET}
    assert ok(client.post(f"{P}/leak-check", json=body, headers=auth(owner)))["copied"]
    assert ok(client.post(f"{P}/leak-check", json={**body, "public": "a coating"}, headers=auth(owner)))["copied"] is None
    assert db.scalar(select(Idea)) is None


# --- edit, scores ----------------------------------------------------------------------------------------
def test_editing_the_teaser_makes_old_scores_history(client, db, people, monkeypatch):
    owner, _, expert = people
    monkeypatch.setattr(service, "_fields_of", lambda *_: {"chemistry"})
    iid = post(client, owner)["id"]
    s = {"novelty": 4, "specificity": 3, "feasibility": 5, "note": "Have you looked at pulsed flow?"}
    assert safe(client.post(f"{P}/ideas/{iid}/scores", json=s, headers=auth(expert)))["scores"]["count"] == 1
    got = ok(client.get(f"{P}/ideas/{iid}/scores", headers=auth(owner)))["items"]
    assert got[0]["note"] == s["note"] and got[0]["current"] and expert.id not in str(got)
    assert client.get(f"{P}/ideas/{iid}/scores", headers=auth(expert)).status_code == 404

    edited = ok(client.patch(f"{P}/ideas/{iid}", json={"teaser": "A coating that keeps salt away.", "acknowledge_disclosure": True}, headers=auth(owner)))
    assert edited["version"] == 2 and edited["scores"]["count"] == 0 and edited["prior_art"] is None
    assert edited["full_text"] == SECRET and "ideamarket.rescore" in kinds(db, expert)
    mine = ok(client.get(f"{P}/scores/mine", headers=auth(expert)))["items"]
    assert mine[0]["score"]["current"] is False and mine[0]["idea"]["id"] == iid
    assert ok(client.post(f"{P}/ideas/{iid}/scores", json=s, headers=auth(expert)))["scores"]["count"] == 1
    assert len(list(db.scalars(select(IdeaScore)))) == 1  # one row per scorer
    ok(client.delete(f"{P}/ideas/{iid}/scores", headers=auth(expert)))
    assert client.delete(f"{P}/ideas/{iid}/scores", headers=auth(expert)).status_code == 404


def test_only_the_owner_edits_and_the_guard_holds(client, people):
    owner, builder, _ = people
    iid = post(client, owner)["id"]
    assert client.patch(f"{P}/ideas/{iid}", json={"title": "Mine now"}, headers=auth(builder)).status_code == 404
    leaky = {"teaser": "coat the reverse osmosis membrane with a doped perovskite layer"}
    assert client.patch(f"{P}/ideas/{iid}", json={**leaky, "acknowledge_disclosure": True}, headers=auth(owner)).status_code == 409
    ok(client.post(f"{P}/ideas/{iid}/withdraw", headers=auth(owner)))
    assert client.patch(f"{P}/ideas/{iid}", json={"title": "New title"}, headers=auth(owner)).status_code == 409


def test_a_builder_cannot_score_the_idea_they_want(client, people, monkeypatch):
    owner, builder, _ = people
    monkeypatch.setattr(service, "_fields_of", lambda *_: {"chemistry"})
    iid = post(client, owner)["id"]
    assert ok(client.get(f"{P}/ideas/{iid}", headers=auth(builder)))["can_score"] is True
    ok(interest(client, iid, builder))
    s = {"novelty": 1, "specificity": 1, "feasibility": 1}
    assert client.post(f"{P}/ideas/{iid}/scores", json=s, headers=auth(builder)).status_code == 403
    seen = ok(client.get(f"{P}/ideas/{iid}", headers=auth(builder)))
    assert seen["can_score"] is False and "builder" in seen["score_block"]


# --- browse ------------------------------------------------------------------------------------------------
def test_search_for_me_sort_and_pages(client, people, monkeypatch):
    owner, builder, expert = people
    a = post(client, owner)["id"]
    b = post(client, owner, title="Quieter fans", teaser="Blades shaped like owl feathers.", fields=["Acoustics"])["id"]
    h = auth(builder)

    def ids(qs):
        return [i["id"] for i in safe(client.get(f"{P}/ideas?{qs}", headers=h))["items"]]

    assert ids("q=owl") == [b] and ids("q=DESALINATION") == [a] and ids("q=%25") == []
    assert ids("q=perovskite") == []  # the sealed text cannot be searched
    monkeypatch.setattr(service, "_fields_of", lambda *_: {"acoustics"})
    assert ids("for_me=true") == [b]
    ok(client.post(f"{P}/ideas/{b}/scores", json={"novelty": 5, "specificity": 5, "feasibility": 5}, headers=auth(expert)))
    assert ids("sort=score") == [b, a]
    first = ok(client.get(f"{P}/ideas?limit=1", headers=h))
    assert len(first["items"]) == 1 and first["next_cursor"] == 1
    assert ok(client.get(f"{P}/ideas?limit=1&cursor=1", headers=h))["next_cursor"] is None


# --- interest, invitations and endings -----------------------------------------------------------------------
def test_decline_and_step_back(client, db, people):
    owner, builder, other = people
    iid = post(client, owner)["id"]
    mid = ok(interest(client, iid, builder))["id"]
    assert interest(client, iid, builder).status_code == 409  # one match per builder
    assert act(client, mid, "withdraw", owner).status_code == 403
    assert act(client, mid, "decline", builder).status_code == 403
    assert act(client, mid, "decline", other).status_code == 404
    assert ok(act(client, mid, "decline", owner))["status"] == "declined"
    assert interest(client, iid, builder).status_code == 409  # no nagging about the same wording
    ok(client.patch(f"{P}/ideas/{iid}", json={"teaser": "A new and clearer teaser.", "acknowledge_disclosure": True}, headers=auth(owner)))
    mid2 = ok(interest(client, iid, builder))["id"]
    assert ok(act(client, mid2, "withdraw", builder))["status"] == "withdrawn"
    assert act(client, mid2, "accept", owner).status_code == 409
    assert ok(interest(client, iid, builder))["status"] == "proposed"  # may change their mind
    assert "ideamarket.declined" in kinds(db, builder) and "ideamarket.withdrawn" in kinds(db, owner)


def test_an_invited_builder_goes_straight_to_the_agreement(client, db, people):
    owner, builder, other = people
    iid = post(client, owner)["id"]
    url = f"{P}/ideas/{iid}/invite"
    assert client.post(url, json={"user_id": builder.id}, headers=auth(other)).status_code == 404
    assert client.post(url, json={"user_id": owner.id}, headers=auth(owner)).status_code == 404
    assert client.post(url, json={"user_id": "nobody"}, headers=auth(owner)).status_code == 404
    m = ok(client.post(url, json={"user_id": builder.id}, headers=auth(owner)))
    assert m["status"] == "invited" and client.post(url, json={"user_id": builder.id}, headers=auth(owner)).status_code == 409
    seen = safe(client.get(f"{P}/matches/{m['id']}", headers=auth(builder)))
    assert seen["role"] == "builder" and seen["can_read_full_text"] is False
    assert sign(client, m["id"], builder).status_code == 409
    got = ok(interest(client, iid, builder))
    assert got["id"] == m["id"] and got["status"] == "accepted" and "ideamarket.invited" in kinds(db, builder)


def test_suggested_builders_are_reachable_adults(client, people, monkeypatch):
    owner, builder, other = people
    from agora.modules.matching import api as matching
    from agora.modules.moderation import api as moderation
    asked = {}

    def find(db, text, exclude_user_ids=(), limit=20, **kw):
        asked["text"] = text
        return [{"user_id": builder.id, "score": 1, "why": "Works on membranes"}, {"user_id": other.id, "score": 0.5, "why": ""}]

    monkeypatch.setattr(matching, "search_people", find)
    monkeypatch.setattr(moderation, "may_reach", lambda db, a, b: b != other.id)
    iid = post(client, owner)["id"]
    r = ok(client.get(f"{P}/ideas/{iid}/builders", headers=auth(owner)))
    assert [i["user_id"] for i in r["items"]] == [builder.id]
    assert MARK not in asked["text"] and "perovskite" not in asked["text"]
    assert client.get(f"{P}/ideas/{iid}/builders", headers=auth(builder)).status_code == 404


def test_an_untouched_match_expires(client, db, people):
    owner, builder, _ = people
    iid = post(client, owner)["id"]
    mid = ok(interest(client, iid, builder))["id"]
    ok(act(client, mid, "accept", owner))
    ok(sign(client, mid, builder))
    assert matches.expire(db) == {"expired": 0}
    assert matches.expire(db, utcnow() + timedelta(days=31)) == {"expired": 1}
    db.commit()  # as the worker does after a job; the requests below read in their own transaction
    m = ok(client.get(f"{P}/matches/{mid}", headers=auth(owner)))
    assert m["status"] == "expired" and not m["builder_signed"]
    assert sign(client, mid, owner).status_code == 409
    assert "ideamarket.expired" in kinds(db, builder) and "ideamarket.expired" in kinds(db, owner)


def test_withdrawing_ends_open_matches_but_not_a_signed_one(client, db, people):
    owner, builder, late = people
    iid, mid = signed(client, owner, builder)
    ok(client.post(f"{P}/ideas/{iid}/reopen", headers=auth(owner)))
    open_mid = ok(interest(client, iid, late))["id"]
    ok(client.post(f"{P}/ideas/{iid}/withdraw", headers=auth(owner)))
    assert ok(client.get(f"{P}/matches/{open_mid}", headers=auth(late)))["status"] == "expired"
    assert client.get(f"{P}/ideas/{iid}", headers=auth(late)).status_code == 404
    kept = ok(client.get(f"{P}/ideas/{iid}", headers=auth(builder)))  # they signed for it
    assert kept["full_text"] == SECRET
    assert ok(client.get(f"{P}/matches/{mid}", headers=auth(owner)))["reads"]["count"] >= 1


# --- terms and signatures -------------------------------------------------------------------------------------
def test_new_terms_void_a_signature_and_a_stale_text_cannot_be_signed(client, db, people):
    owner, builder, _ = people
    iid = post(client, owner)["id"]
    mid = ok(interest(client, iid, builder))["id"]
    ok(act(client, mid, "accept", owner))
    first = ok(sign(client, mid, builder))
    assert first["builder_signed"] and "500.00 EUR" in first["agreement"]
    new = {**first["terms"], "amount_minor": 70_000, "credit_share_pct": 30}
    changed = ok(act(client, mid, "terms", owner, {"terms": new}))
    assert not changed["builder_signed"] and changed["terms_by_me"] and "700.00 EUR" in changed["agreement"]
    assert "30% of the credit" in changed["agreement"]
    old = act(client, mid, "sign", builder, {"agreement_sha256": first["agreement_sha256"]})
    assert old.status_code == 409 and act(client, mid, "sign", builder).status_code == 400
    assert ok(act(client, mid, "terms", builder, {"terms": new}))["terms_by_me"] is False  # same terms: no change
    ok(sign(client, mid, builder))
    ok(sign(client, mid, owner))
    assert act(client, mid, "terms", owner, {"terms": {**new, "amount_minor": 1}}).status_code == 409
    assert "ideamarket.terms" in kinds(db, builder)


def test_the_note_cannot_give_the_idea_away_by_accident(client, people):
    owner, builder, _ = people
    iid = post(client, owner)["id"]
    mid = ok(interest(client, iid, builder))["id"]
    r = act(client, mid, "terms", owner, {"terms": {"note": "coat the reverse osmosis membrane with a doped perovskite layer"}})
    assert r.status_code == 409 and "perovskite" not in r.text


@pytest.mark.parametrize("bad", [
    {"years": float("inf")}, {"years": 2.5}, {"years": 0}, {"years": 21}, {"revenue_share_pct": 26},
    {"revenue_share_pct": -1}, {"revenue_share_pct": 0, "credit": False}, {"amount_minor": 1_000_001},
    {"amount_minor": True}, {"currency": "XYZ"}, {"credit_share_pct": 101}, {"note": "plus 2% equity"},
    {"stock_options": 1}, {"surprise": 1}, {"cap_minor": "a lot"},
])
def test_terms_that_make_no_sense_are_refused(bad):
    from agora.core.errors import BadRequest
    with pytest.raises(BadRequest):
        terms.normalize(bad)


# --- payment --------------------------------------------------------------------------------------------------
def test_the_deal_card_carries_the_signed_amount(client, db, people):
    owner, builder, other = people
    _, mid = signed(client, owner, builder)
    assert act(client, mid, "deal", other).status_code == 404
    assert act(client, mid, "deal", builder, {"amount_minor": 1}).status_code == 409
    m = safe(act(client, mid, "deal", owner))
    assert m["deal_id"] and m["deal_state"] == "proposed"
    deal = ok(client.get(f"/v1/escrow/deals/{m['deal_id']}", headers=auth(builder)))
    assert deal["total_minor"] == 50_000 and deal["currency"] == "EUR" and deal["buyer_id"] == builder.id
    assert safe(act(client, mid, "deal", builder))["deal_id"] == m["deal_id"]  # once
    ok(client.post(f"/v1/escrow/deals/{m['deal_id']}/cancel", headers=auth(builder)))
    again = ok(act(client, mid, "deal", builder))
    assert again["deal_id"] != m["deal_id"]  # a cancelled card can be opened anew


def test_no_payment_in_the_agreement_means_no_deal(client, people):
    owner, builder, _ = people
    _, mid = signed(client, owner, builder, terms={"credit_share_pct": 40, "revenue_share_pct": 0})
    assert act(client, mid, "deal", builder).status_code == 409


def test_escrow_and_referee_off(client, people, monkeypatch):
    owner, builder, _ = people
    monkeypatch.setattr(service, "_escrow", lambda: None)
    monkeypatch.setattr(service, "_referee", lambda: None)
    _, mid = signed(client, owner, builder)
    m = ok(act(client, mid, "deal", builder))
    assert m["deal_id"] is None and m["payments_available"] is False and m["overlap_available"] is False
    assert ok(act(client, mid, "overlap", builder, {"existing_work": "old notes"}))["overlap_check"] == "skipped"


# --- nothing leaks before both have signed ------------------------------------------------------------------------
def test_no_trace_of_the_secret_before_both_signed(client, db, people, caplog):
    owner, builder, expert = people
    iid = post(client, owner)["id"]
    mid = ok(interest(client, iid, builder))["id"]
    ok(client.post(f"{P}/ideas/{iid}/prior-art", headers=auth(owner)))
    ok(act(client, mid, "accept", owner))
    ok(sign(client, mid, owner))
    for u in (builder, expert):
        for url in (f"{P}/ideas", f"{P}/ideas?q=perovskite", f"{P}/ideas/{iid}", f"{P}/matches", f"{P}/matches/{mid}",
                    f"{P}/ideas/{iid}/scores", f"{P}/scores/mine", "/v1/notifications"):
            assert MARK not in client.get(url, headers=auth(u)).text, url
        assert MARK not in str(api.export_user_data(db, u.id))
    assert act(client, mid, "overlap", builder, {"existing_work": SECRET}).status_code == 409  # no guessing by check
    rows = [str((n.title, n.body, n.data)) for n in db.scalars(select(Notification))]
    rows += [str(e.payload) for e in db.scalars(select(EventLog))]
    rows += [str((i.title, i.teaser, i.prior_art, i.full_text_enc)) for i in db.scalars(select(Idea))]
    assert not any(MARK in r or "perovskite" in r for r in rows) and MARK not in caplog.text
    assert MARK in str(api.export_user_data(db, owner.id))  # the owner's own export has it


# --- report, leaving -------------------------------------------------------------------------------------------------
def test_report(client, people):
    owner, builder, _ = people
    iid = post(client, owner)["id"]
    url = f"{P}/ideas/{iid}/report"
    assert ok(client.post(url, json={"reason": "spam", "details": "copied"}, headers=auth(builder)))["report_id"]
    assert client.post(url, json={"reason": "spam"}, headers=auth(owner)).status_code == 400


@pytest.mark.parametrize("who", ["owner", "builder"])
def test_deleting_an_account_midway(client, db, people, who):
    owner, builder, _ = people
    iid = post(client, owner)["id"]
    mid = ok(interest(client, iid, builder))["id"]
    gone, left = (owner, builder) if who == "owner" else (builder, owner)
    api.delete_user_data(db, gone.id)
    db.commit()  # the requests below read in their own transaction
    db.expire_all()
    m = db.get(IdeaMatch, mid)
    assert m is None or m.status not in ("invited", "proposed", "accepted")
    r = client.get(f"{P}/matches/{mid}", headers=auth(left))
    assert r.status_code in (200, 404) and MARK not in r.text
    if who == "owner":
        i = db.get(Idea, iid)
        assert i is None or not i.full_text_enc
        assert client.get(f"{P}/ideas/{iid}", headers=auth(left)).status_code == 404


def test_routes_are_for_adult_humans(client, db, make_user, people):
    owner, _, _ = people
    bot = make_user("Bot", is_agent=True)
    iid = post(client, owner)["id"]
    assert client.patch(f"{P}/ideas/{iid}", json={"title": "Better"}, headers=auth(bot)).status_code == 403
    assert client.post(f"{P}/ideas/{iid}/invite", json={"user_id": owner.id}, headers=auth(bot)).status_code == 403
    assert interest(client, iid, bot).status_code == 403
    assert client.get(f"{P}/ideas").status_code == 401

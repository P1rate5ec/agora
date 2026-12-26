"""What an anonymous reviewer is promised: no route, count, order, alias, time, event or record says who they are, and
no answer reveals who accepted, declined, is blocked or is connected to whom."""
import pytest

from agora.core import groups
from tests.publishing.helpers import Api, invite_and_accept, notes, reviewed


@pytest.fixture
def ada(client, posted):
    return Api(client, posted.a1)


@pytest.fixture
def revs(client, make_user):
    return [Api(client, make_user(f"Rev {c}")) for c in "ZYX"]


def test_alias_does_not_follow_the_order_of_inviting(ada, revs, posted):
    ids = [invite_and_accept(ada, r, posted.mid, anonymous=True) for r in revs]
    # the last person invited is the first to send a review
    revs[2].post(f"/invitations/{ids[2]}/review", 201, recommendation="reject", summary="Third invited, first in.")
    revs[0].post(f"/invitations/{ids[0]}/review", 201, recommendation="accept", summary="First invited, second in.")
    got = [(r["reviewer_alias"], r["recommendation"]) for r in ada.get(f"/manuscripts/{posted.mid}/reviews")]
    assert got == [("Reviewer 1", "reject"), ("Reviewer 2", "accept")]
    assert all(set(r) & {"reviewer_id", "reviewer_name"} == set() for r in ada.get(f"/manuscripts/{posted.mid}/reviews"))
    assert "T" not in ada.get(f"/manuscripts/{posted.mid}/reviews")[0]["date"]  # the day only


def test_group_never_learns_who_accepted_or_declined(client, db, ada, revs, posted):
    url = f"/manuscripts/{posted.mid}/invitations"
    for r in revs:
        ada.post(url, 201, reviewer_id=r.user.id)
    before = ada.get(url)
    assert [p["display_name"] for p in before["invited_by_me"]] == ["Rev X", "Rev Y", "Rev Z"]  # by name, not by time
    ids = {r.user.id: r.get("/invitations/mine")[0]["id"] for r in revs}
    revs[0].post(f"/invitations/{ids[revs[0].user.id]}/respond", accept=True, anonymous=True)
    revs[1].post(f"/invitations/{ids[revs[1].user.id]}/respond", accept=False)
    assert ada.get(url) == before  # nothing the group sees moved
    assert not [n for n in notes(db, posted.a1.id) if "respon" in n.kind or "declin" in n.kind]
    # taking an invitation back answers the same for someone who accepted, declined or did nothing
    for r in revs:
        ada.delete(f"{url}/{r.user.id}")
    after = ada.get(url)
    assert all(p["withdrawn"] for p in after["invited_by_me"]) and after["waiting"] and after["invited"] == 3
    assert revs[0].get(f"/invitations/{ids[revs[0].user.id]}")["status"] == "accepted"  # their work is not thrown away
    assert revs[2].get(f"/invitations/{ids[revs[2].user.id]}")["status"] == "withdrawn"
    # other members of the group are not told whom ada invited
    m = Api(client, posted.m).get(url)
    assert m["invited_by_me"] == [] and not any(r.user.id in str(m) for r in revs)


def test_second_invitation_by_someone_else_gives_nothing_away(client, db, ada, revs, posted):
    url = f"/manuscripts/{posted.mid}/invitations"
    ada.post(url, 201, reviewer_id=revs[0].user.id)
    ada.post(url, 409, reviewer_id=revs[0].user.id)
    alan = Api(client, posted.a2)
    r = alan.post(url, 201, reviewer_id=revs[0].user.id)
    assert set(r) == {"id", "manuscript_id", "reviewer_id"}
    assert len([n for n in notes(db, revs[0].user.id) if n.kind == "publishing.review_invitation"]) == 1


def test_anonymity_lasts_over_rounds(ada, revs, posted):
    rev = revs[0]
    rv = reviewed(ada, rev, posted.mid, anonymous=True)
    assert rv["reviewer_alias"] == "Reviewer 1"
    ada.post(f"/manuscripts/{posted.mid}/revision", 201, content="# v2")
    second = next(i for i in rev.get("/invitations/mine") if i["round"] == 2)
    assert second["anonymous"] is True
    # accepting without ticking "anonymous" again must not unmask the first review
    assert rev.post(f"/invitations/{second['id']}/respond", accept=True, anonymous=False)["anonymous"] is True
    out = rev.post(f"/invitations/{second['id']}/review", 201, recommendation="accept", summary="Fixed.", signed=True)
    assert out["signed"] is False and out["reviewer_alias"] == "Reviewer 1"
    assert rev.user.id not in str(ada.get(f"/manuscripts/{posted.mid}/reviews"))
    # after the revision the inviter still sees only the name they typed, not that this person was asked again
    assert ada.get(f"/manuscripts/{posted.mid}/invitations")["invited_by_me"] == [
        {"user_id": rev.user.id, "display_name": "Rev Z", "withdrawn": False}]
    assert ada.post(f"/manuscripts/{posted.mid}/invitations", 201, reviewer_id=rev.user.id)


def test_no_public_orcid_credit_for_an_anonymous_review(db, ada, revs, posted, _fake_clients):
    revs[0].user.orcid = "0000-0001-5109-3700"
    db.commit()
    iid = invite_and_accept(ada, revs[0], posted.mid, anonymous=True)
    body = {"recommendation": "minor", "summary": "ok", "orcid_credit": True}
    revs[0].post(f"/invitations/{iid}/review", 400, **body)
    revs[0].post(f"/invitations/{iid}/review", 201, **{**body, "orcid_credit": False})
    assert _fake_clients.orcid.reviews == []
    assert _fake_clients.doi.registered[-1]["metadata"]["authors"] == []


def test_events_and_public_page_name_only_signed_reviewers(client, db, ada, revs, posted, monkeypatch):
    from agora.core import events

    seen = []
    real = events.publish
    monkeypatch.setattr(events, "publish", lambda d, kind, payload=None: (seen.append((kind, payload)), real(d, kind, payload))[1])
    for r, anon in ((revs[0], True), (revs[1], False)):
        iid = invite_and_accept(ada, r, posted.mid, anonymous=anon)
        r.post(f"/invitations/{iid}/review", 201, recommendation="minor", summary="ok")
    sent = [p for k, p in seen if k == "publishing.review_submitted"]
    assert "reviewer_id" not in sent[0] and sent[1]["reviewer_id"] == revs[1].user.id
    url = f"/v1/publishing/public/papers/{posted.mid}"
    assert client.get(url).json()["reviews"] == []  # not before the round is over
    ada.post(f"/manuscripts/{posted.mid}/close-round")
    page = client.get(url)
    assert [r["reviewer"] for r in page.json()["reviews"]] == ["Reviewer 1", "Rev Y"]
    for u in (*(r.user for r in revs), posted.a1, posted.a2, posted.m):
        assert u.id not in page.text  # no account ids on a public page
    assert posted.g.id not in page.text and "Rev Z" not in page.text


def test_reviewers_write_independently(client, ada, revs, posted):
    ids = [invite_and_accept(ada, r, posted.mid) for r in revs[:2]]
    ada.post(f"/manuscripts/{posted.mid}/invitations", 201, reviewer_id=revs[2].user.id)
    revs[0].post(f"/invitations/{ids[0]}/review", 201, recommendation="reject", summary="Bad.")
    url = f"/manuscripts/{posted.mid}/reviews"
    assert revs[1].get(url) == []  # not before their own round is over
    revs[2].get(url, 404)  # invited only
    ada.post(f"/manuscripts/{posted.mid}/close-round")
    assert len(revs[1].get(url)) == 1
    # closing cannot keep out a review that is on its way
    revs[1].post(f"/invitations/{ids[1]}/review", 201, recommendation="accept", summary="Good.")
    assert len(ada.get(url)) == 2


def test_refusals_read_the_same_whatever_the_reason(client, db, ada, revs, posted, make_user, monkeypatch):
    """Blocked, connected, banned and closed to requests: one answer. The admin log has the difference."""
    from agora.modules.moderation import service as mod
    from agora.modules.requests import api as reqs

    blocked, friend, banned, shut = (make_user(n) for n in ("B", "F", "N", "S"))
    mod.block(db, blocked.id, posted.a2.id)
    banned.status = "banned"
    db.commit()
    from agora.modules.moderation import safety

    monkeypatch.setattr(reqs, "connections_of", lambda d, u: [posted.a1.id] if u == friend.id else [])
    real = safety.can_request
    monkeypatch.setattr(safety, "can_request", lambda d, a, b: (False, "not_accepting") if b == shut.id else real(d, a, b))
    said = {ada.post(f"/manuscripts/{posted.mid}/invitations", 409, reviewer_id=u.id)["detail"] for u in (blocked, friend, banned, shut)}
    said.add(ada.post(f"/manuscripts/{posted.mid}/invitations", 409, reviewer_id="nobody")["detail"])
    assert said == {"this person cannot be invited to review this manuscript"}
    ada.get("/admin/conflicts", 403)
    log = Api(client, make_user("Admin"), "admin").get("/admin/conflicts")
    assert {x["reason"] for x in log} == {"blocked relationship with an author", "connected to an author"}
    # asking twice does not fill the log
    ada.post(f"/manuscripts/{posted.mid}/invitations", 409, reviewer_id=friend.id)
    assert len(Api(client, make_user("Admin"), "admin").get("/admin/conflicts")) == 2


def test_conflict_that_appears_after_the_invitation(client, db, ada, revs, posted):
    rev = revs[0]
    inv = ada.post(f"/manuscripts/{posted.mid}/invitations", 201, reviewer_id=rev.user.id)["id"]
    groups.add_member(db, posted.g.id, rev.user.id)
    db.commit()
    assert "privacy choices" in rev.post(f"/invitations/{inv}/respond", 409, accept=True)["detail"]
    rev.post(f"/invitations/{inv}/respond", accept=False)
    other = invite_and_accept(ada, revs[1], posted.mid)
    groups.add_member(db, posted.g.id, revs[1].user.id)
    db.commit()
    revs[1].post(f"/invitations/{other}/review", 409, recommendation="accept", summary="My friends are great")


def test_an_author_cannot_block_a_reviewer_to_stop_a_review(client, db, ada, revs, posted):
    from agora.modules.moderation import service as mod

    iid = invite_and_accept(ada, revs[0], posted.mid)
    mod.block(db, posted.a1.id, revs[0].user.id)
    db.commit()
    revs[0].post(f"/invitations/{iid}/review", 201, recommendation="reject", summary="It does not hold.")

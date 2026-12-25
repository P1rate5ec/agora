"""Review rounds from every side: drafts, stepping down, closing, revising, reminders, expiry, abuse limits."""
from datetime import timedelta

import pytest

from agora.core.ids import utcnow
from agora.modules.publishing import review
from agora.modules.publishing.models import PubInvitation
from tests.publishing.helpers import Api, invite_and_accept, notes, reviewed


@pytest.fixture
def ada(client, posted):
    return Api(client, posted.a1)


@pytest.fixture
def rev(client, make_user):
    return Api(client, make_user("Rev"))


def test_reviewer_workspace(client, ada, rev, posted, make_user):
    inv = ada.post(f"/manuscripts/{posted.mid}/invitations", 201, reviewer_id=rev.user.id, why="You know this method.")["id"]
    page = rev.get(f"/invitations/{inv}")
    assert page["why"] == "You know this method." and page["abstract"] and page["authors"] and page["status"] == "invited"
    rev.get(f"/invitations/{inv}/manuscript", 404)
    rev.put(f"/invitations/{inv}/draft", 400, summary="x")
    ada.get(f"/invitations/{inv}", 404)  # not even the person who invited
    rev.post(f"/invitations/{inv}/respond", accept=True)
    assert rev.get(f"/invitations/{inv}/manuscript")["version"] == 1
    rev.put(f"/invitations/{inv}/draft", summary="Half a thought", recommendation="major")
    assert rev.get(f"/invitations/{inv}")["draft"]["summary"] == "Half a thought"
    assert rev.get("/invitations/mine")[0]["has_draft"]
    assert "Half a thought" not in str(ada.get(f"/manuscripts/{posted.mid}/invitations")) + str(ada.get(f"/manuscripts/{posted.mid}/reviews"))
    rev.post(f"/invitations/{inv}/review", 400, recommendation="major", summary="  ")
    rev.post(f"/invitations/{inv}/review", 400, recommendation="brilliant", summary="ok")
    rv = rev.post(f"/invitations/{inv}/review", 201, recommendation="major", summary="Done")
    rev.post(f"/invitations/{inv}/review", 409, recommendation="major", summary="Again")
    done = rev.get(f"/invitations/{inv}")
    assert done["draft"] is None and [r["id"] for r in done["reviews"]] == [rv["id"]]


def test_reviewer_can_step_down_after_accepting(ada, rev, posted):
    iid = invite_and_accept(ada, rev, posted.mid)
    rev.post(f"/invitations/{iid}/respond", accept=False)
    rev.post(f"/invitations/{iid}/review", 409, recommendation="minor", summary="x")
    assert ada.get(f"/manuscripts/{posted.mid}/invitations")["waiting"] is False


def test_text_under_review_cannot_change(ada, rev, posted):
    iid = invite_and_accept(ada, rev, posted.mid)
    ada.post(f"/manuscripts/{posted.mid}/versions", 409, content="swapped")
    ada.post(f"/manuscripts/{posted.mid}/revision", 409, content="swapped")
    assert rev.get(f"/invitations/{iid}/manuscript")["content"].startswith("# A study")


def test_round_without_reviews_can_be_ended(db, ada, rev, posted):
    """Used to be a dead end when everyone declined."""
    ada.post(f"/manuscripts/{posted.mid}/invitations", 201, reviewer_id=rev.user.id)
    assert ada.post(f"/manuscripts/{posted.mid}/close-round")["status"] == "preprint_posted"
    assert "publishing.review_over" in [n.kind for n in notes(db, rev.user.id)]
    ada.post(f"/manuscripts/{posted.mid}/close-round", 409)
    # the same person can be asked again later
    ada.post(f"/manuscripts/{posted.mid}/invitations", 201, reviewer_id=rev.user.id)
    assert rev.get("/invitations/mine")[0]["status"] == "invited"


def test_revision_asks_only_people_who_took_part(client, db, ada, rev, posted, make_user):
    no, late, gone = (Api(client, make_user(n)) for n in ("No", "Late", "Gone"))
    inv = ada.post(f"/manuscripts/{posted.mid}/invitations", 201, reviewer_id=no.user.id)["id"]
    no.post(f"/invitations/{inv}/respond", accept=False)
    late_id = invite_and_accept(ada, late, posted.mid)
    g = invite_and_accept(ada, gone, posted.mid)
    gone.post(f"/invitations/{g}/review", 201, recommendation="minor", summary="ok")
    first = reviewed(ada, rev, posted.mid)
    gone.user.status = "banned"
    db.commit()
    ada.post(f"/manuscripts/{posted.mid}/revision", 400, content="# A study\nbody")  # nothing changed
    m = ada.post(f"/manuscripts/{posted.mid}/revision", 201, content="# v2")
    assert m["round"] == 2
    db.expire_all()
    assert {i.reviewer_id for i in db.query(PubInvitation).filter_by(round=2)} == {rev.user.id, late.user.id}
    late.post(f"/invitations/{late_id}/review", 409, recommendation="minor", summary="too late")
    n = next(x for x in notes(db, rev.user.id) if x.title == "A revised preprint to review")
    second = rev.get(f"/invitations/{n.data['invitation_id']}")
    assert second["round"] == 2 and second["status"] == "invited"
    # what a reviewer of round 1 got back
    ada.post(f"/reviews/{first['id']}/responses", 201, text="We fixed it.")
    reply = next(x for x in notes(db, rev.user.id) if x.kind == "publishing.review_reply")
    assert reply.data["invitation_id"]
    assert rev.get(f"/manuscripts/{posted.mid}/reviews")


def test_only_authors_answer_reviews(client, ada, rev, posted):
    rv = reviewed(ada, rev, posted.mid)
    Api(client, posted.m).post(f"/reviews/{rv['id']}/responses", 403, text="hi")
    ada.post(f"/reviews/{rv['id']}/responses", 400, text=" ")
    out = ada.post(f"/reviews/{rv['id']}/responses", 201, text="Thanks")
    seen = rev.get(f"/manuscripts/{posted.mid}/reviews")[0]["responses"][0]
    assert seen["id"] == out["id"] and seen["author_name"] == "Ada Lovelace"


def test_reminders_skip_people_who_cannot_act_and_old_invitations_lapse(client, db, ada, rev, posted, make_user):
    gone = Api(client, make_user("Gone"))
    for r in (rev, gone):
        ada.post(f"/manuscripts/{posted.mid}/invitations", 201, reviewer_id=r.user.id, due_days=3)
    gone.user.status = "banned"
    db.commit()
    assert review.send_reminders(db, utcnow() + timedelta(days=1)) == 1
    db.commit()
    text = next(n for n in notes(db, rev.user.id) if n.kind == "publishing.review_reminder")
    assert text.data["invitation_id"] and "A study" in text.body
    assert review.send_reminders(db, utcnow() + timedelta(days=30)) == 0
    db.commit()
    assert rev.get("/invitations/mine")[0]["status"] == "expired"
    assert ada.get(f"/manuscripts/{posted.mid}/invitations")["waiting"] is False


def test_limits_on_inviting(client, db, ada, posted, make_user):
    url = f"/manuscripts/{posted.mid}/invitations"
    for i in range(12):
        ada.post(url, 201, reviewer_id=make_user(f"R{i}").id)
    ada.post(url, 409, reviewer_id=make_user("One more").id)
    ada.post(url, 422, reviewer_id="x", due_days=-5)
    ada.post(url, 422, reviewer_id="x", due_days=10**9)


def test_abusive_words_are_refused(ada, rev, posted, monkeypatch):
    from agora.modules.moderation import api as moderation

    monkeypatch.setattr(moderation, "check_text", lambda t: (False, ["wordlist:slur"]) if "slur" in t else (False, ["spam:repeated_links"]))
    iid = invite_and_accept(ada, rev, posted.mid)
    rev.post(f"/invitations/{iid}/review", 400, recommendation="minor", summary="you slur")
    rev.post(f"/invitations/{iid}/review", 201, recommendation="minor", summary="see https://a.org https://b.org https://c.org https://d.org")


def test_two_reviews_at_the_same_moment_keep_apart(db, posted, ada, rev):
    """The database refuses a second invitation or version even if two requests slip past the checks."""
    from sqlalchemy.exc import IntegrityError

    ada.post(f"/manuscripts/{posted.mid}/invitations", 201, reviewer_id=rev.user.id)
    db.add(PubInvitation(manuscript_id=posted.mid, reviewer_id=rev.user.id, invited_by="x", round=1))
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()

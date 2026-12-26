"""A deleted member leaves no trace in votes and disputes, and never blocks the people who stay."""
from __future__ import annotations

import json

from sqlalchemy import select

from agora.core import groups
from agora.modules.account import erasure
from agora.modules.governance import api, disputes, service
from agora.modules.governance.models import GovDispute, GovMediationNote, GovMediator, GovProposal, GovVote
from tests.privacy.sweep import traces


def _team(db, make_user, n=4):
    us = [make_user(f"Member {i}") for i in range(n)]
    g = groups.create_group(db, "Lab", us[0].id, [u.id for u in us[1:]], ai_policy="read")
    db.commit()
    return us, g


def _left(db, uid):
    return [t for t in traces(db, [uid]) if t.table.startswith("governance_")]


def test_votes_keep_their_result_without_the_voter(db, make_user):
    us, g = _team(db, make_user)
    gone = us[1]
    service.create_charter(db, g.id, us[0].id, "standard", {"quorum": 1.0})
    done = api.propose(db, g.id, gone.id, "custom", {"asked_by": gone.id}, "Buy the freezer")
    for u in us:
        service.cast_vote(db, done["id"], u.id, "yes")
    voted = api.propose(db, g.id, us[0].id, "custom", {}, "Voted before leaving")
    service.cast_vote(db, voted["id"], gone.id, "no")
    silent = api.propose(db, g.id, us[0].id, "custom", {}, "Had not voted")
    for u in (us[0], us[2]):
        service.cast_vote(db, silent["id"], u.id, "yes")
    before = api.vote_result(db, done["id"])["tally"]
    assert api.export_user_data(db, gone.id)["proposals"][0]["title"] == "Buy the freezer"

    erasure.start(db, gone.id)
    assert _left(db, gone.id) == []
    assert api.vote_result(db, done["id"])["tally"] == before
    assert service.tally(db, db.get(GovProposal, voted["id"]))["no"] == 1  # the vote they cast still counts
    p = db.get(GovProposal, silent["id"])
    assert sorted(p.eligible) == sorted([us[0].id, us[2].id, us[3].id])
    service.cast_vote(db, p.id, us[3].id, "yes")  # everyone who is left has voted: full quorum is still possible
    assert p.status == "passed"
    assert len(db.scalars(select(GovVote).where(GovVote.proposal_id == done["id"])).all()) == 4


def test_nobody_is_admitted_after_leaving(db, make_user):
    us, g = _team(db, make_user)
    new = make_user("Newcomer Person")
    p = api.propose(db, g.id, us[0].id, "admit_member", {"user_id": new.id}, "Admit")
    erasure.start(db, new.id)
    assert db.get(GovProposal, p["id"]).status == "cancelled" and _left(db, new.id) == []


def test_disputes_end_or_get_a_new_mediator(db, make_user):
    a, b, m1, m2 = (make_user(n) for n in ("Ann", "Ben", "Mia", "Moe"))
    disputes.volunteer(db, m1.id, "I listen well")
    d = api.open_dispute(db, a.id, "credit", "x1", [b.id], "He left my name out")
    row = db.get(GovDispute, d["id"])
    assert row.mediator_id == m1.id
    disputes.add_note(db, row.id, m1.id, "private note")
    disputes.volunteer(db, m2.id)
    erasure.start(db, m1.id)
    assert row.mediator_id == m2.id and row.status == "mediation" and _left(db, m1.id) == []
    assert not db.scalars(select(GovMediationNote)).all()
    assert [m.user_id for m in db.scalars(select(GovMediator))] == [m2.id]
    disputes.propose_resolution(db, row.id, m2.id, "Add the name")
    disputes.respond(db, row.id, a.id, True)
    erasure.start(db, a.id)
    assert row.status == "unresolved" and _left(db, a.id) == []
    assert "left my name" not in json.dumps(api.dispute_status(db, row.id))

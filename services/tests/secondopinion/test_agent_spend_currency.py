"""An AI agent's spending allowance is in one currency. Second Opinion tells the passport which currency the expert
charges, so an allowance in one currency never pays a price in another (the owner approves that one)."""
from __future__ import annotations

import pytest

from agora.modules.secondopinion import payment
from agora.modules.secondopinion.models import Escalation
from tests.passport.helpers import allow, mkagent


@pytest.mark.parametrize("currency, allowed", [("CAD", True), ("USD", False)])
def test_the_allowance_currency_is_checked(client, db, make_user, currency, allowed):
    owner, expert = make_user("Owner"), make_user("Expert")
    agent = mkagent(client, owner)
    assert allow(client, owner, agent, purposes=["secondopinion"], currency="CAD").status_code == 200
    esc = Escalation(requester_id=owner.id, agent_id=agent["id"], question="Is this right?", claimed_by=expert.id,
                     price_minor=500, currency=currency)
    db.add(esc)
    db.flush()
    assert payment.authorize_agent_spend(db, esc) is allowed

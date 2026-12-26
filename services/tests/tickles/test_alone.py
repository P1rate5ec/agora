"""Shared worlds with every other switchable module off."""
from tests.alone import only
from tests.tickles import test_tickles as flow

world = flow.world


def test_a_proposal_is_voted_into_the_world_alone(client, db, world):
    with only("tickles"):
        flow.test_acceptance_into_canon_in_order_with_event_and_notification(client, db, world)
        flow.test_branching_and_reality_meter(client, world)

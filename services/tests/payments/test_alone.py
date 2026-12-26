"""Payments with every other switchable module off."""
from agora.core.groups import create_group
from tests.alone import only
from tests.payments import test_routes as flow

no_vote = flow.no_vote


def test_top_up_and_plans_work_alone(client, db, make_user):
    a, b, c = make_user("A"), make_user("B"), make_user("C")
    g = create_group(db, "Lab", a.id, [b.id, c.id])
    db.commit()
    world = (g, a, b, c, make_user("Out"))
    with only("payments"):
        flow.test_topup_checkout_and_webhook_flow(client, world, db)
        flow.test_plan_crud_contributions_and_sponsor(client, world, db)

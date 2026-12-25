"""Organisations with every other switchable module off."""
from tests.alone import only
from tests.business import test_business as flow
from tests.business import test_flows as more


def test_an_organisation_and_its_briefs_work_alone(client, db, make_user, chat):
    with only("business"):
        flow.test_free_plan_brief_limit_and_hand_flow(client, db, make_user, chat)


def test_plans_and_their_end_work_alone(client, db, make_user):
    with only("business"):
        more.test_plan_requests_terms_expiry_and_downgrade(client, db, make_user)

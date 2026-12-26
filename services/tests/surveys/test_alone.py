"""Surveys with every other switchable module off: polls are free and work; a priced survey is refused, never given away."""
from tests.alone import only
from tests.conftest import auth
from tests.surveys import test_flows as flow


def test_a_free_poll_runs_alone_and_a_paid_survey_waits(client, db, make_user):
    with only("surveys"):
        flow.test_answered_list_allows_withdrawing_later(client, db, make_user)
        flow.test_free_text_report_and_reactions(client, db, make_user)
        owner = make_user("p")
        sid = flow._draft(client, owner)
        r = client.post(f"/v1/surveys/{sid}/publish", headers=auth(owner))
        assert r.status_code == 503 and "not available yet" in r.json()["detail"]
        assert flow._get(client, owner, sid)["status"] == "draft"

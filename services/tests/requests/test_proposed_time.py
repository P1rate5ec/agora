from datetime import timedelta

from agora.core.ids import utcnow
from tests.conftest import auth


def test_proposed_time_reads_plainly_in_the_intro(client, make_user, chat):
    a, b = make_user("A"), make_user("B")
    when = (utcnow() + timedelta(days=400)).replace(month=1, day=12, hour=15, minute=0, second=0, microsecond=0)
    body = {"to_user_id": b.id, "proposed_time": when.isoformat()}
    rid = client.post("/v1/requests", json=body, headers=auth(a)).json()["id"]
    assert client.get("/v1/requests/incoming", headers=auth(b)).json()[0]["proposed_time"]
    assert client.post(f"/v1/requests/{rid}/accept", headers=auth(b)).status_code == 200
    assert f"Proposed time: 12 January {when.year}, 15:00 UTC" in str(chat.calls)


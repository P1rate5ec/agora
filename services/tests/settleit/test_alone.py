"""Settling a disagreement with every other switchable module off: the agreed test is still fixed by its fingerprint."""
from tests.alone import only
from tests.conftest import auth
from tests.settleit import test_settleit as flow


def test_a_disagreement_is_settled_alone(client, make_user):
    a, b, lab = make_user("Ann"), make_user("Ben"), make_user("Lab")
    d = "/v1/settleit/disputes"
    with only("settleit"):
        did = flow.start(client, a, b)
        assert client.post(f"{d}/{did}/tests", json=flow.TEST, headers=auth(a)).status_code == 201
        for u in (a, b):
            r = client.post(f"{d}/{did}/sign", json={"version": 1}, headers=auth(u))
        assert r.json()["status"] == "sealed" and r.json()["seal_id"] is None
        paid = client.post(f"{d}/{did}/lab", json={"lab_user_id": lab.id, "amount_minor": 5000}, headers=auth(a))
        assert paid.status_code == 400 and "not available yet" in paid.json()["detail"]
        for u in (a, b):
            r = client.post(f"{d}/{did}/lab", json={"lab_user_id": lab.id}, headers=auth(u))
            assert r.status_code == 200, r.text
        assert client.post(f"{d}/{did}/lab/answer", json={"accept": True}, headers=auth(lab)).json()["status"] == "running"
        r = client.post(f"{d}/{did}/result", json={"outcome": "a_supported", "notes": "A was 12% higher in both runs.",
                                                   "data_sha256": "a" * 64}, headers=auth(lab))
        assert r.status_code == 201, r.text
        assert client.get(f"{d}/{did}", headers=auth(a)).json()["status"] == "resulted"

"""Regression tests of the live walk and second review."""
from datetime import timedelta

from agora.core.ids import utcnow
from tests.blindvalidation.test_http import PROTO_SHA, _on, w  # noqa: F401 - fixtures


def test_each_side_reads_its_own_name(w):  # noqa: F811
    """The own name was left out, so a team saw itself as "a former member" on its own study and record."""
    sid = w.to("result")
    for who in (w.team, w.lab):
        s = w.get(who, f"/studies/{sid}")
        assert (s["team_name"], s["lab_name"]) == ("Team Lead", "Lab Head")
        assert w.get(who, "/studies")[0]["team_name"] == "Team Lead"
        w.post(who, f"/studies/{sid}/publish")
    for who in (w.team, w.lab, w.other):
        assert w.get(who, f"/public/{sid}")["lab_name"] == "Lab Head"
        assert w.get(who, "/public")["items"][0]["team_name"] == "Team Lead"


def test_characters_the_database_cannot_store_are_dropped(w):  # noqa: F811
    sid = w.new(title="Does it\x00 bind?")  # Postgres refuses U+0000 in text: this was a server error
    assert w.get(w.team, f"/studies/{sid}")["title"] == "Does it bind?"
    w.post(w.team, "/studies", {"title": "\x00", "agree_publication": True}, 400)


def test_the_lab_agrees_to_the_date_it_read(w):  # noqa: F811
    """The team could move the deadline to an hour from now in the moment before the lab agrees."""
    first, soon = (utcnow() + timedelta(days=30)).isoformat(), (utcnow() + timedelta(hours=2)).isoformat()
    sid = w.to("protocol_sealed", result_deadline=first)
    read = w.get(w.lab, f"/studies/{sid}")["result_deadline"]
    now = w.post(w.team, f"/studies/{sid}/deadline", {"result_deadline": soon})["result_deadline"]
    agree = {"protocol_sha256": PROTO_SHA, "result_deadline": read}
    r = w.post(w.lab, f"/studies/{sid}/protocol/agree", agree, 409)
    assert "date" in r["detail"]
    w.post(w.lab, f"/studies/{sid}/protocol/agree", {**agree, "result_deadline": now})


def test_a_step_that_is_over_is_refused_in_plain_words(w):  # noqa: F811
    sid = w.to("lab_accepted")
    r = w.post(w.team, f"/studies/{sid}/lab", {"lab_id": w.other.id}, 409)
    assert "lab_accepted" not in r["detail"] and "expected" not in r["detail"]

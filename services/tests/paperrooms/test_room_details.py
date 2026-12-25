"""Summaries without a model, a member's own words, papers typed in by hand, unsafe links, host changes, deletion."""
import json

import httpx
import pytest

from agora.core import events, groups
from agora.core.models import GroupMember
from agora.modules.integrations.clients import OpenAlexClient
from agora.modules.integrations.clients_more import reset_clients, set_client
from agora.modules.paperrooms import api, clubs, identifiers, joining, litmap, resolver
from agora.modules.paperrooms.models import ClubPaper, ClubVote, MemberPref, PaperRoom
from agora.modules.paperrooms.text import chat_line, safe_url
from tests.conftest import auth

URL = "/v1/paperrooms"
PAPER = {"title": "Attention", "abstract": "We propose a thing.", "doi": "10.5555/attn", "year": 2017, "authors": ["A"]}


@pytest.fixture(autouse=True)
def fake_resolver():
    r = resolver.FakePaperResolver({"10.5555/attn": PAPER})
    resolver.set_resolver(r)
    yield r
    resolver.set_resolver(None)


def _json_llm(fake_llm):
    fake_llm.responder = lambda s, m: json.dumps({"summary": "An AI summary.", "questions": ["Why?"]})


def _open(client, user, **body):
    r = client.post(URL, json={"identifier": "10.5555/attn", **body}, headers=auth(user))
    assert r.status_code == 200, r.text
    return r.json()


def _posts(chat):
    return json.dumps([str(v) for v in chat.__dict__.values()])


# ---------------------------------------------------------------- AI summary
@pytest.mark.parametrize("answer", ["[fake-llm] <paper> Title: Attention", "Sorry, I cannot help.", '{"summary": 5}'])
def test_without_a_model_nothing_is_called_an_ai_summary(client, make_user, fake_llm, chat, answer):
    fake_llm.responder = lambda s, m: answer
    room = _open(client, make_user())
    assert room["summary"] == "" and room["summary_is_ai"] is False and room["summary_state"] == "unavailable"
    assert len(room["questions"]) == 3 and room["questions_are_ai"] is False
    assert "Written by AI" not in _posts(chat) and "fake-llm" not in _posts(chat)


def test_a_model_error_leaves_a_working_room_and_can_be_retried(client, db, make_user, fake_llm, monkeypatch):
    from datetime import timedelta

    from agora.core.ids import utcnow

    def boom(s, m):
        raise RuntimeError("provider down")

    u = make_user()
    fake_llm.responder = boom
    room = _open(client, u)
    assert room["summary_state"] == "unavailable"
    _json_llm(fake_llm)
    assert client.post(f"{URL}/{room['id']}/regenerate", headers=auth(u)).status_code == 429  # just tried
    row = db.get(PaperRoom, room["id"])
    row.last_regen_at = utcnow() - timedelta(minutes=1)
    db.commit()
    again = client.post(f"{URL}/{room['id']}/regenerate", headers=auth(u)).json()
    assert again["summary"] == "An AI summary." and again["summary_is_ai"] and again["summary_state"] == "ready"
    # a later failure keeps the summary that works
    row = db.get(PaperRoom, room["id"])
    db.refresh(row)
    row.last_regen_at = utcnow() - timedelta(minutes=10)
    db.commit()
    fake_llm.responder = boom
    assert client.post(f"{URL}/{room['id']}/regenerate", headers=auth(u)).json()["summary"] == "An AI summary."


def test_member_can_hide_the_ai_summary_for_themselves_and_write_their_own(client, db, make_user, fake_llm):
    _json_llm(fake_llm)
    a, b, c, out = make_user("Ada"), make_user("Bo"), make_user("Cy"), make_user()
    room = _open(client, a)
    for u in (b, c):
        groups.add_member(db, room["group_id"], u.id)
    db.commit()
    rid = room["id"]
    assert client.put(f"{URL}/{rid}/summary/hidden", json={"hidden": True}, headers=auth(b)).json() == {"hidden": True}
    assert client.put(f"{URL}/{rid}/summary/hidden", json={"hidden": True}, headers=auth(b)).status_code == 200  # twice is fine
    assert client.get(f"{URL}/{rid}", headers=auth(b)).json()["summary_hidden"] is True
    assert client.get(f"{URL}/{rid}", headers=auth(a)).json()["summary_hidden"] is False
    mine = client.put(f"{URL}/{rid}/summary", json={"text": " In my words. "}, headers=auth(b)).json()["member_summary"]
    assert mine == {"text": "In my words.", "by": "Bo", "mine": True}
    assert client.get(f"{URL}/{rid}", headers=auth(a)).json()["member_summary"]["mine"] is False
    assert client.put(f"{URL}/{rid}/summary", json={"text": "No, mine"}, headers=auth(c)).status_code == 403
    assert client.put(f"{URL}/{rid}/summary", json={"text": ""}, headers=auth(a)).json()["member_summary"] is None  # the host may
    for path, body in (("summary", {"text": "x"}), ("summary/hidden", {"hidden": True}), ("details", {"title": "abc"}),
                       ("audience", {"audience": "mine"})):
        assert client.put(f"{URL}/{rid}/{path}", json=body, headers=auth(out)).status_code == 404, path


def test_a_hostile_paper_cannot_mention_everyone_or_plant_links_in_chat(client, make_user, fake_llm, chat, fake_resolver):
    fake_resolver.papers["10.5555/attn"] = {**PAPER, "title": "Hi @**all** ![x](https://evil.example/p.png)\n# big"}
    fake_llm.responder = lambda s, m: json.dumps({"summary": "See @**everyone** [here](https://evil.example)", "questions": []})
    _open(client, make_user())
    assert "@**" not in _posts(chat) and "](" not in _posts(chat)
    assert chat_line("a\nb `c`") == "a b c"


# ---------------------------------------------------------------- finding the paper
def test_lookup_says_plainly_when_a_paper_is_not_found(client, make_user):
    u = make_user()
    r = client.get(f"{URL}/lookup", params={"identifier": "10.1234/nothing"}, headers=auth(u)).json()
    assert r["found"] is False and r["paper"] is None and r["doi"] == "10.1234/nothing"
    bad = client.get(f"{URL}/lookup", params={"identifier": "my favourite paper"}, headers=auth(u))
    assert bad.status_code == 400 and "Paste a DOI" in bad.json()["detail"]


@pytest.mark.parametrize("link", [
    "http://169.254.169.254/latest/meta-data", "http://localhost:5432/x", "file:///etc/passwd", "https://[::1]/a", "https://[bad",
    "gopher://x/10.1234/a", "https://evil.example/", "10.1234/../../admin", "10.1234/a?x=1", "10.1234/a#b", "10.1234//evil.example",
    "https://doi.org/10.1234/a%2f..%2f..%2fb", "10.1234/a%0d%0aHost:x", "arxiv.org@evil.example/abs/2301.00001"])
def test_a_link_is_never_fetched_and_odd_ones_are_refused(client, make_user, fake_resolver, link):
    r = client.get(f"{URL}/lookup", params={"identifier": link}, headers=auth(make_user()))
    assert r.status_code == 400, r.text
    assert fake_resolver.calls == []


def test_only_the_bare_identifier_reaches_the_metadata_service(client, make_user, fake_resolver):
    r = client.get(f"{URL}/lookup", params={"identifier": "https://evil.example/redirect/10.5555/attn"}, headers=auth(make_user()))
    assert r.status_code == 200 and fake_resolver.calls == ["10.5555/attn"]
    assert identifiers.parse_identifier("https://doi.org/10.1000/xyz123").doi == "10.1000/xyz123"


@pytest.mark.parametrize("url", ["javascript:alert(1)", "http://127.0.0.1/a", "http://2130706433/", "https://a:b@x.org/", "http://box.local/",
                                 "ftp://x.org/a", "https://intranet/a", "https://x.org/a b"])
def test_unsafe_links_are_not_shown(url):
    assert safe_url(url) == ""


def test_a_paper_typed_in_by_hand(client, make_user, fake_llm):
    _json_llm(fake_llm)
    u = make_user()
    details = {"title": "A chapter without a DOI", "authors": ["N. Body"], "year": 1998, "abstract": "Typed in.", "url": "https://press.example.org/9"}
    room = client.post(URL, json={"details": details}, headers=auth(u)).json()
    assert room["paper"]["title"] == details["title"] and room["paper"]["details"] == "member" and room["paper"]["can_edit"]
    assert room["summary_state"] == "off" and fake_llm.calls == []  # a member's text goes to AI only when they ask
    again = client.post(URL, json={"details": details}, headers=auth(u)).json()
    assert again["id"] == room["id"] and not again["created"]
    asked = client.post(URL, json={"details": {**details, "title": "Another"}, "ai_summary": True}, headers=auth(u)).json()
    assert asked["summary"] == "An AI summary."
    assert client.post(URL, json={"details": {**details, "url": "javascript:alert(1)"}}, headers=auth(u)).status_code == 400
    assert client.post(URL, json={}, headers=auth(u)).status_code == 400
    assert client.post(URL, json={"details": {"title": "x"}}, headers=auth(u)).status_code == 422


def test_details_can_be_filled_in_later_but_not_over_the_record(client, db, make_user, fake_llm):
    u, other = make_user(), make_user()
    room = _open(client, u, identifier="10.1234/unknown")
    assert room["paper"]["details"] == "none" and room["paper"]["title"] == "10.1234/unknown"
    groups.add_member(db, room["group_id"], other.id)
    db.commit()
    path = f"{URL}/{room['id']}/details"
    assert client.put(path, json={"title": "Real title"}, headers=auth(other)).status_code == 403
    done = client.put(path, json={"title": "Real title", "abstract": "Mine."}, headers=auth(u)).json()
    assert done["paper"]["title"] == "Real title" and done["paper"]["doi"] == "10.1234/unknown"
    assert client.post(f"{URL}/{room['id']}/regenerate", headers=auth(other)).status_code == 403  # not theirs to send to AI
    found = _open(client, u)
    assert client.put(f"{URL}/{found['id']}/details", json={"title": "Fake"}, headers=auth(u)).status_code == 400


def test_citations_come_from_the_metadata_client(db):
    seen = []

    def reply(req: httpx.Request) -> httpx.Response:
        seen.append(str(req.url))
        return httpx.Response(200, json={"id": "https://openalex.org/W9", "referenced_works": ["https://openalex.org/W1"]})

    set_client("openalex", OpenAlexClient(transport=httpx.MockTransport(reply)))
    try:
        assert resolver._citations("10.1/a") == ("W9", ["W1"])
        assert seen[0].startswith("https://api.openalex.org/works/")
    finally:
        reset_clients()
    assert resolver._citations("10.1/a") == (None, [])  # offline stand-in: no request at all


def test_map_lines_use_openalex_ids_and_never_claimed_authorship(client, db, make_user, monkeypatch):
    a, out = make_user("Ada"), make_user()
    g = groups.create_group(db, "G", a.id)
    resolver.set_resolver(resolver.FakePaperResolver({
        "10.1234/a": {"title": "A", "doi": "10.1234/a", "openalex_id": "W1", "references": ["W2"]},
        "10.1234/b": {"title": "B", "doi": "10.1234/b", "openalex_id": "W2"}}))
    club = clubs.create_club(db, a.id, g.id, "club")
    for d in ("10.1234/a", "10.1234/b"):
        clubs.queue_paper(db, club.id, a.id, d)
    monkeypatch.setattr("agora.modules.integrations.api.works_for", lambda db, uid: [{"doi": "10.1234/a", "unverified": True}])
    m = litmap.literature_map(db, g.id, a.id)
    assert m["edges"] == [{"from": "doi:10.1234/a", "to": "doi:10.1234/b", "kind": "cites"}]
    assert all(n["wrote"] == [] for n in m["nodes"]) and m["members"] == {a.id: "You"}
    db.commit()
    assert client.get(f"{URL}/maps/{g.id}", headers=auth(out)).json() == client.get(f"{URL}/maps/nope", headers=auth(out)).json()


# ---------------------------------------------------------------- people
def test_a_closed_account_inside_does_not_lock_the_door_but_a_block_does(db, make_user):
    host, gone, new = make_user(), make_user(), make_user()
    g = groups.create_group(db, "Paper: x", host.id, [gone.id], kind="paper_room")
    gone.status = "banned"
    db.flush()
    assert joining._may_join(db, g.id, new.id)
    from agora.modules.moderation import service as mod

    mod.block(db, gone.id, new.id)
    assert not joining._may_join(db, g.id, new.id)


def test_when_the_host_leaves_someone_else_hosts_and_the_door_closes(client, db, make_user):
    a, b = make_user(), make_user()
    room = _open(client, a, audience="network")
    groups.add_member(db, room["group_id"], b.id)
    db.commit()
    assert client.post(f"{URL}/{room['id']}/leave", headers=auth(a)).status_code == 200
    db.expire_all()
    assert db.query(GroupMember).filter_by(group_id=room["group_id"], left_at=None).one().role == "admin"
    row = db.get(PaperRoom, room["id"])
    assert row.created_by == b.id and row.audience == "mine"
    assert client.get(f"{URL}/{room['id']}", headers=auth(b)).json()["is_host"] is True


def test_deleting_an_account_removes_every_trace(client, db, make_user):
    a, b = make_user("Ada"), make_user("Bo")
    alone, shared = _open(client, a), _open(client, a, identifier="10.1234/zz", audience="network")
    groups.add_member(db, shared["group_id"], b.id)
    db.commit()
    client.put(f"{URL}/{shared['id']}/summary", json={"text": "Ada's words"}, headers=auth(a))
    client.put(f"{URL}/{shared['id']}/summary/hidden", json={"hidden": True}, headers=auth(a))
    g = groups.create_group(db, "Club", a.id, member_ids=[b.id])
    club = clubs.create_club(db, a.id, g.id, "JC", wake_start=0, wake_end=2)
    club.burden = {a.id: 3, b.id: 1}
    paper = clubs.queue_paper(db, club.id, a.id, "10.1234/q")
    clubs.vote(db, paper.id, a.id)
    db.commit()
    s = client.post(f"{URL}/clubs/{club.id}/sessions", json={"start_at": "2030-01-01T10:00:00Z"}, headers=auth(a))
    assert s.status_code == 400  # too far ahead
    assert client.post(f"{URL}/clubs/{club.id}/schedule", headers=auth(a)).status_code == 200
    out = api.export_user_data(db, a.id)
    assert out["votes"] and out["switches"] and any(r["my_summary"] == "Ada's words" for r in out["paper_rooms"])
    events.publish(db, "user.deleted", {"user_id": a.id})
    db.commit()
    db.expire_all()
    assert db.get(PaperRoom, alone["id"]) is None
    row = db.get(PaperRoom, shared["id"])
    assert row.created_by == "" and row.member_summary == "" and row.audience == "mine"
    assert db.query(ClubVote).count() == 0 and db.query(MemberPref).count() == 0 and db.query(ClubPaper).one().proposed_by == ""
    from agora.modules.paperrooms.models import ClubSession, JournalClub

    left = json.dumps([[str(v) for v in vars(r).values()] for m in (PaperRoom, JournalClub, ClubSession, ClubPaper) for r in db.query(m)])
    assert a.id not in left and b.id in left


def test_outcomes_are_counts_for_staff_only(client, make_user):
    u = make_user()
    _open(client, u)
    assert client.get(f"{URL}/admin/outcomes", headers=auth(u)).status_code == 403
    got = client.get(f"{URL}/admin/outcomes", headers=auth(u, "moderator")).json()
    assert got == {"days": 7, "rooms_opened": 1, "people_per_room": 1.0, "clubs_running": 0, "meetings_held": 0}


def test_rooms_are_listed_in_pages(client, make_user):
    u = make_user()
    for i in range(3):
        _open(client, u, identifier=f"10.1234/p{i}")
    page = client.get(URL, params={"limit": 2}, headers=auth(u)).json()
    assert len(page["rooms"]) == 2 and page["more"]
    rest = client.get(URL, params={"limit": 2, "offset": 2}, headers=auth(u)).json()
    assert len(rest["rooms"]) == 1 and not rest["more"]

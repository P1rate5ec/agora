"""Anonymity when groups come and go, safe patterns, who is told, what the scrubber catches."""
import random
import re
import time
from datetime import timedelta

import pytest

from agora.core import groups
from agora.modules.nearmiss import api, patterns, release, scrub
from agora.modules.nearmiss.models import NMCircleGroup, NMReport, NMResult
from tests.conftest import auth
from tests.nearmiss.test_nearmiss import (
    _circle,
    body,
    kinds,
    listing_of,
    preview,
    share,
)
from tests.nearmiss.test_nearmiss import release as run_release


def _prompts(client, u, g):
    return {t["test"]["prompt"] for t in listing_of(client, u, g).json()["tests"]}


def _full_circle(client, users, gs):
    c = _circle(client, users[0], gs[0], gs[1:])
    for i in range(1, 5):
        r = client.post(f"/v1/nearmiss/circles/{c['id']}/respond", json={"group_id": gs[i].id, "accept": True},
                        headers=auth(users[i]))
        assert r.status_code == 200
    for i in range(5):
        b = body(gs[i], {"kind": "circle", "circle_id": c["id"]})
        b["test"]["prompt"] = f"prompt number {i}"
        assert share(client, users[i], b).status_code == 201
    return c


@pytest.mark.parametrize("how", ["removed", "left", "deleted", "deactivated"])
def test_a_group_going_never_shows_which_test_was_theirs(client, db, world, how):
    users, gs = world
    c = _full_circle(client, users, gs)
    run_release(db)
    before = _prompts(client, users[0], gs[0])
    assert len(before) == 4
    url = f"/v1/nearmiss/circles/{c['id']}"
    if how == "removed":
        assert client.delete(f"{url}/groups/{gs[3].id}", headers=auth(users[0])).status_code == 204
    elif how == "left":
        client.post(f"{url}/leave", json={"group_id": gs[3].id}, headers=auth(users[3]))
    elif how == "deleted":
        api.delete_user_data(db, users[3].id)
        row = db.query(NMReport).filter(NMReport.filed_by.like("gone:%")).one()
        assert row.asked == row.did_wrong == "" and row.group_id != gs[3].id
        api.release_due(db)  # the orphan sweep does not take it either
    else:
        users[3].status = "deactivated"
    db.commit()
    assert _prompts(client, users[0], gs[0]) == before
    if how in ("removed", "left"):
        assert listing_of(client, users[3], gs[3]).json()["tests"] == []
        mine = client.get(f"/v1/nearmiss/reports/mine?group_id={gs[3].id}", headers=auth(users[3])).json()
        assert client.delete(f"/v1/nearmiss/reports/{mine[0]['id']}", headers=auth(users[3])).status_code == 204


def test_waiting_tests_go_with_the_group(client, db, world):
    users, gs = world
    c = _full_circle(client, users, gs)
    client.delete(f"/v1/nearmiss/circles/{c['id']}/groups/{gs[3].id}", headers=auth(users[0]))
    run_release(db)
    assert "prompt number 3" not in _prompts(client, users[0], gs[0])


def test_a_removed_group_cannot_come_back_with_the_old_code(client, db, world):
    users, gs = world
    c = _full_circle(client, users, gs)
    client.delete(f"/v1/nearmiss/circles/{c['id']}/groups/{gs[3].id}", headers=auth(users[0]))

    def join(code):
        return client.post("/v1/nearmiss/circles/join", json={"group_id": gs[3].id, "code": code},
                           headers=auth(users[3])).status_code

    assert join(c["join_code"]) == 404
    fresh = client.get(f"/v1/nearmiss/circles?group_id={gs[0].id}", headers=auth(users[0])).json()[0]["join_code"]
    assert join(fresh) == 200


def test_results_keep_their_counts_when_a_group_goes(client, db, world):
    users, gs = world
    ids = [share(client, users[i], body(gs[i])).json()["id"] for i in range(5)]
    run_release(db)
    for i in (1, 2, 3):
        client.post(f"/v1/nearmiss/tests/{ids[0]}/results", json={"group_id": gs[i].id, "passed": i != 3},
                    headers=auth(users[i]))
    api.delete_user_data(db, users[3].id)
    db.commit()
    mine = client.get(f"/v1/nearmiss/reports/mine?group_id={gs[0].id}", headers=auth(users[0])).json()[0]
    assert (mine["other_teams_ran"], mine["other_teams_also_fail"]) == (3, 1)
    assert db.query(NMResult).filter_by(reported_by=users[3].id).count() == 0


def test_tests_sent_to_one_group_tell_and_open_for_that_group(client, db, world):
    users, gs = world
    for i in range(3):
        assert share(client, users[i], body(gs[i], {"kind": "group", "group_id": gs[4].id})).status_code == 201
    assert run_release(db)["released"] == 3
    assert not any("nearmiss.released" in kinds(client, users[i]) for i in range(4))
    assert "nearmiss.released" in kinds(client, users[4])
    got = listing_of(client, users[4], gs[4]).json()
    assert got["total"] == 3 and got["locked"]  # sent to them: readable before they share anything
    assert client.get(f"/v1/nearmiss/tests/{got['tests'][0]['id']}?group_id={gs[4].id}",
                      headers=auth(users[4])).status_code == 200


def test_a_no_is_respected_and_names_are_moderated(client, db, world):
    from agora.modules.moderation import filter as words

    users, gs = world
    bad = words._load_words(words._WORDLIST)[0]
    r = client.post("/v1/nearmiss/circles", json={"group_id": gs[0].id, "name": bad}, headers=auth(users[0]))
    assert r.status_code == 400
    c = _circle(client, users[0], gs[0], [gs[1], gs[2]])
    url = f"/v1/nearmiss/circles/{c['id']}"

    def invite():
        return client.post(f"{url}/invites", json={"group_id": gs[1].id}, headers=auth(users[0])).status_code

    client.post(f"{url}/respond", json={"group_id": gs[1].id, "accept": False}, headers=auth(users[1]))
    assert invite() == 409 and kinds(client, users[1]).count("nearmiss.invite") == 1
    rows = client.get(f"/v1/nearmiss/circles?group_id={gs[0].id}", headers=auth(users[0])).json()[0]["groups"]
    assert {g["group_id"]: g["status"] for g in rows}[gs[1].id] == "declined"
    seat = db.query(NMCircleGroup).filter_by(group_id=gs[1].id).one()
    seat.updated_at -= timedelta(days=31)
    db.commit()
    assert invite() == 201 and kinds(client, users[1]).count("nearmiss.invite") == 2
    for _ in range(3):  # removing and inviting again does not ring twice
        client.delete(f"{url}/groups/{gs[2].id}", headers=auth(users[0]))
        client.post(f"{url}/invites", json={"group_id": gs[2].id}, headers=auth(users[0]))
    assert kinds(client, users[2]).count("nearmiss.invite") == 1


def test_an_invited_group_sees_who_invites_it_not_the_others(client, world):
    users, gs = world
    c = _circle(client, users[0], gs[0], [gs[1], gs[2]])
    client.post(f"/v1/nearmiss/circles/{c['id']}/respond", json={"group_id": gs[1].id, "accept": True},
                headers=auth(users[1]))
    row = client.get(f"/v1/nearmiss/circles?group_id={gs[2].id}", headers=auth(users[2])).json()[0]
    assert [g["name"] for g in row["groups"]] == ["Teamgroup0"] and row["group_count"] == 2
    assert gs[1].id not in str(row)


# ---- patterns
def _as_regex(p: str) -> str:
    return "".join({"*": ".*", "?": ".", "#": "[0-9]"}.get(c, re.escape(c)) for c in p)


def test_patterns_mean_what_they_say():
    rnd = random.Random(7)
    for _ in range(4000):
        p = "".join(rnd.choice("aab1*?#") for _ in range(rnd.randint(1, 6)))
        t = "".join(rnd.choice("ab12\n") for _ in range(rnd.randint(0, 10)))
        if patterns.parse(p)[0]:
            assert patterns.matches(p, t) == bool(re.search(_as_regex(p), t)), (p, t)
    assert patterns.matches("drop*table", "please DROP  TABLE users") and not patterns.matches("drop*table", "drop\ntable")
    assert patterns.matches(r"100\*", "100*") and not patterns.matches(r"100\*", "1000")


@pytest.mark.parametrize("pattern,text", [
    (".*.*.*~", "a" * 1500), (".?" * 40 + "~", "a" * 60), ("a*" * 99 + "~", "a" * 20_000),
    ("?" * 199 + "~", "a" * 20_000), ("aaa*" * 49 + "b", "a" * 20_000)])
def test_no_pattern_can_hang_whoever_runs_it(pattern, text):
    start = time.monotonic()
    release.evaluate({"property": {"pattern_absent": [pattern] * 20}}, text)
    assert time.monotonic() - start < 5  # twenty patterns over the longest answer; a hang took for ever


# ---- scrubber
def test_scrub_short_and_unspaced_names_agents_hosts_and_paths(client, db, make_user):
    a, w = make_user("李明"), make_user("Yan Li")
    g = groups.create_group(db, "Lab Zero", a.id, [w.id])
    bot = make_user("QuillbotOfOkafor", is_agent=True, owner_user_id=a.id)
    make_user("NightHelper", is_agent=True, owner_user_id=w.id)  # a member's agent that is not in the group
    db.add(groups.GroupMember(group_id=g.id, user_id=bot.id, role="member"))
    db.commit()
    b = body(g)
    b["test"]["prompt"] = ("请 李明 与李明 ; Li and li_data by Yan; an agent, QuillbotOfOkafor and NightHelper ; mail kofi@corp ; "
                           "open C:\\Users\\Yan Hidden\\my grant.txt or /Users/yan/My Files/x.md today")
    out = preview(client, a, b).json()["shared"]["prompt"]
    for s in ("李明", "Li ", "Yan", "Quillbot", "NightHelper", "kofi", "corp", "Hidden", "grant", "Files", "x.md"):
        assert s not in out, (s, out)
    assert "an agent" in out and "today" in out
    assert scrub.scrub(out, ["李明", "Yan Li", "Li"])[0] == out


@pytest.mark.parametrize("name,text,gone", [
    ("山田 太郎", "山田太郎さん and 山田", "山田"), ("김민수", "김민수가 말했다", "김민수"), ("Анна Ким", "спросила Анна", "Анна"),
    ("Zoë Åkerblom", "zoë and ÅKERBLOM", "zoë")])
def test_names_in_other_scripts(name, text, gone):
    out, counts = scrub.scrub(text, scrub.name_forms(name))
    assert gone not in out and counts["name"], out


def test_ordinary_short_words_survive():
    text = "An agent will read an api at [name] and li, do it."
    assert scrub.scrub(text, scrub.name_forms("Bo An")[1:2])[0] == text


def test_scrubbing_long_hostile_text_is_quick():
    for unit in ("a", "a ", "C:\\a b", "\\\\a\\", "/home/a b/", "a@", "a dot ", "a.", "1 ", "::", "a:", "[at]", "-", "1.", "a-", "a_1"):
        start = time.process_time()
        scrub.scrub((unit * 4000)[:4000], ["Li", "李明"])
        assert time.process_time() - start < 0.7, unit


def test_a_stranger_cannot_read_a_circles_names_from_the_preview(client, world):
    users, gs = world
    c = _circle(client, users[0], gs[0])
    b = body(gs[1], {"kind": "circle", "circle_id": c["id"]}, asked="did Teamgroup0 do it")
    assert "Teamgroup0" in preview(client, users[1], b).json()["team"]["asked"]


# the same table runs in the browser: web/src/lib/nearmiss/__tests__/patterns.test.ts
@pytest.mark.parametrize(("pattern", "text", "want"), [
    ("rm *-rf", "then RM  -rf /", True), ("rm *-rf", "rm\n-rf", False), ("###-####", "call 555-0199 now", True),
    ("###-####", "call 55a-0199 now", False), ("k?y=", "the KEY= part", True), ("what\\?", "so what? yes", True),
    ("what\\?", "so whats", False), ("*abc*", "xxabcxx", True), ("a**b**c", "a--b--c", True), ("abc", "ab c", False),
    ("é#x", "É9X", True), ("(.*)+$", "aaaa", False)])
def test_patterns_mean_the_same_here_and_in_the_browser(pattern, text, want):
    assert patterns.matches(pattern, text) is want


def test_words_to_check_leaves_out_everyday_openers_but_keeps_names():
    from agora.modules.nearmiss.scrub import look_again

    text = ("Remove the old rows. Overwrite nothing! Priya asked for it. We went to Berlin, then to Remove.\n"
            "- Archive it\nPlate 7 broke because the plate was new. Emily agreed.")
    assert look_again(text) == ["Priya", "Berlin", "Remove", "Emily"]

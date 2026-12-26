"""The pages a rater gets: what they contain, what they must never give away, and who is in each list."""
from __future__ import annotations

import base64
import copy
import hashlib
import json
import re

import pytest
from matching_rating import arms, build, profiles, rule

from .conftest import DELETE_BY, TODAY, make_kit


def page_data(html: str) -> dict:
    return json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', html, re.DOTALL).group(1))


def person(pid: str, **kw) -> dict:
    base = {"id": pid, "name": f"Sample {pid}", "basis": "public", "keys": [f"k-{pid}"], "fields": ["Ecology"],
            "bio": "I count pollinators in city parks.", "works": []}
    return {**base, **kw}


def work(title: str, *authors: str) -> dict:
    return {"title": title, "abstract": title, "year": 2024, "coauthor_keys": [f"k-{a}" if len(a) < 4 else a
                                                                               for a in authors]}


def small() -> dict:
    """a rates. b co-wrote with a. c shares a third co-author with a. d has the same words. e is unrelated."""
    return {"meta": {"synthetic": True}, "people": [
        person("a", rater=True, basis="consented", works=[work("Pollinator counts", "a", "b"),
                                                          work("Bee surveys", "a", "third")]),
        person("b", works=[work("Pollinator counts", "a", "b")]),
        person("c", bio="I model river floods.", works=[work("Flood models", "c", "third")]),
        person("d", works=[work("Pollinator counts in parks", "d")]),
        person("e", bio="Cement chemistry.", fields=["Materials"], works=[work("Cement kilns", "e")]),
    ]}


def test_arms_follow_their_definitions() -> None:
    got = arms.build_lists(profiles.parse(small()), per_arm=6, seed=1)["a"]
    assert got.ranker == "network" and got.pool == 3
    assert got.lists["coauthor"] == ["c"]  # shares "third"; b is a colleague and in no list
    assert got.lists["words"][0] == "d"
    assert all("b" not in people and "a" not in people for people in got.lists.values())
    assert "c" in got.lists["current"] and "d" in got.lists["current"]
    assert sorted(got.lists["random"]) == ["c", "d", "e"]
    assert got.lists["random"][-1] == "e"  # the same field comes first


def test_current_defaults_ignore_switches_set_in_the_shell(monkeypatch) -> None:
    plain = arms.build_lists(profiles.parse(small()), per_arm=6, seed=1)["a"].lists["current"]
    monkeypatch.setenv("AGORA_MATCHING_RANKER", "classic")
    got = arms.build_lists(profiles.parse(small()), per_arm=6, seed=1)["a"]
    assert got.lists["current"] == plain and got.ranker == "network"
    import os

    assert os.environ["AGORA_MATCHING_RANKER"] == "classic"  # put back afterwards


def test_a_rater_is_shown_to_others_only_with_permission() -> None:
    raw = small()
    raw["people"][3].update(rater=True, basis="consented")
    assert "d" not in arms.build_lists(profiles.parse(raw), 6, 1)["a"].lists["words"]
    raw["people"][3]["may_be_shown"] = True
    assert "d" in arms.build_lists(profiles.parse(raw), 6, 1)["a"].lists["words"]


@pytest.mark.parametrize(("change", "message"), [
    ({"basis": None}, "basis must be"),
    ({"basis": "public", "rater": True}, "consented"),
    ({"name": ""}, "name is missing"),
])
def test_profiles_without_a_basis_are_refused(change, message) -> None:
    raw = small()
    raw["people"][1].update(change)
    with pytest.raises(profiles.ProfileError, match=message):
        profiles.parse(raw)


def test_pages_are_blind_and_offline(kit_dir, key, community) -> None:
    keys = {k for p in community["people"] for k in p["keys"]}
    for code, rater in key["raters"].items():
        html = (kit_dir / "pages" / f"rating-{code}.html").read_text(encoding="utf-8")
        data = page_data(html)
        assert [i["id"] for i in data["items"]] == [i["item_id"] for i in rater["items"]]
        assert all(set(i) == {"id", "person"} for i in data["items"])
        shown = json.dumps(data)
        for secret in (*keys, "synthetic:", "coauthor", "random", "repeat", "candidate", "arm_lists", "shelf"):
            assert secret not in shown, secret
        assert not re.search(r'"s\d{3}"', shown)  # no person ids
        assert "http://" not in html and "https://" not in html
        assert "default-src 'none'" in html
        script = re.findall(r"<script>(.*?)</script>", html, re.DOTALL)
        digest = base64.b64encode(hashlib.sha256(script[0].encode()).digest()).decode()
        assert len(script) == 1 and f"'sha256-{digest}'" in html
        assert "2027-03-31" in html and "the organiser" in html


def test_each_candidate_once_and_repeats_come_later(key) -> None:
    for rater in key["raters"].values():
        items = rater["items"]
        firsts = [i for i in items if i["repeat_of"] is None]
        assert len({i["candidate"] for i in firsts}) == len(firsts)
        assert {i["candidate"] for i in firsts} == {p for people in rater["arm_lists"].values() for p in people}
        for i in firsts:
            assert i["arms"] == [a for a in rule.ARMS if i["candidate"] in rater["arm_lists"][a]]
        place = {i["item_id"]: n for n, i in enumerate(items)}
        repeats = [i for i in items if i["repeat_of"]]
        assert len(repeats) == 4
        assert all(place[r["item_id"]] - place[r["repeat_of"]] >= 4 for r in repeats)


def test_hostile_profile_text_stays_text(tmp_path) -> None:
    raw = small()
    bad = '</script><script>alert(1)</script><img src=x onerror=alert(2)> write me: someone@example.org \u202egpj'
    raw["people"][3].update(name=bad, bio=bad)
    make_kit(tmp_path, raw)
    html = next((tmp_path / "pages").iterdir()).read_text(encoding="utf-8")
    assert "<script>alert" not in html and "<img" not in html and html.count("</script>") == 2
    assert "someone@example.org" not in html and "\u202e" not in html
    names = [i["person"]["name"] for i in page_data(html)["items"]]
    assert any(n.startswith("</script>") for n in names)  # kept, as data


def test_real_profiles_stay_out_of_the_repository(tmp_path) -> None:
    raw = small()
    raw["meta"] = {}
    with pytest.raises(build.BuildError, match="outside"):
        build.build(profiles.parse(raw), build.REPO / "kit-out", DELETE_BY, "me", today=TODAY)
    assert not (build.REPO / "kit-out").exists()
    make_kit(tmp_path, raw)
    with pytest.raises(build.BuildError, match="already holds"):
        make_kit(tmp_path, raw)


def test_date_and_contact_are_required(tmp_path) -> None:
    c = profiles.parse(small())
    with pytest.raises(build.BuildError, match="future"):
        build.build(c, tmp_path, TODAY, "me", today=TODAY)
    with pytest.raises(build.BuildError, match="contact"):
        build.build(c, tmp_path, DELETE_BY, "  ", today=TODAY)


def test_same_seed_same_pages(tmp_path, community) -> None:
    a = make_kit(tmp_path / "a", copy.deepcopy(community), seed=5)
    b = make_kit(tmp_path / "b", copy.deepcopy(community), seed=5)
    assert a["raters"] == b["raters"] and a["kit_id"] == b["kit_id"]

"""Pieces around the network ranker, each behind its own switch: the co-author index table, both-direction scoring, the exposure cap, and the "people you already publish with" list."""
from __future__ import annotations

import pytest

from agora.modules.matching import api, coauthor_index, colleagues, exposure, mutual, network, service
from agora.modules.matching.fingerprint import get_fingerprint
from agora.modules.matching.models import CoauthorKey, Exposure, ExposureCounted
from tests.conftest import auth
from tests.matching.fixtures import BIOLOGIST, ECONOMIST, PHYSICIST, STRING_THEORIST
from tests.matching.test_network_ranker import _ids, _member, _refresh, _work

A_ID, B_ID = "0000-0002-1825-0097", "0000-0001-5109-3700"


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setenv(network.MODE_ENV, "network")


def _village(db, make_user, world):
    """Ana shares co-authors with several people; Col has published with her (her ORCID iD is in his record)."""
    ana = _member(db, make_user, world, "Ana", PHYSICIST, [_work("p1", A_ID, "x1", "x2", "x3")], orcid=A_ID)
    col = _member(db, make_user, world, "Col", BIOLOGIST, [_work("p1", "https://orcid.org/" + A_ID, B_ID, "x1")],
                  orcid=B_ID)
    two = _member(db, make_user, world, "Two", ECONOMIST, [_work("p2", "t", "x1", "x2")])
    one = _member(db, make_user, world, "One", STRING_THEORIST, [_work("p3", "o", "X3")])  # other case: no link
    rare = _member(db, make_user, world, "Rare", ECONOMIST, [_work("p4", "r", "x3")])
    lone = _member(db, make_user, world, "Lone", BIOLOGIST)
    people = [ana, col, two, one, rare, lone]
    _refresh(db, *people)
    return people


# --- co-author index

def test_index_gives_the_same_answers_as_the_scan(db, make_user, world, on, monkeypatch):
    people = _village(db, make_user, world)
    for viewer in people:
        fp = get_fingerprint(db, viewer.id)
        own = network.identity_keys(db, viewer.id, viewer.orcid)
        for excluded in ({viewer.id}, {viewer.id, people[2].id}):
            assert coauthor_index.candidates(db, fp, excluded, own) == network.network_candidates(db, fp, excluded, own)
    monkeypatch.setenv(coauthor_index.READ_ENV, "off")
    scan = [service.suggestions(db, p.id) for p in people]
    monkeypatch.delenv(coauthor_index.READ_ENV)
    assert coauthor_index.enabled()
    assert [service.suggestions(db, p.id) for p in people] == scan


def test_index_follows_the_fingerprint_and_can_be_rebuilt(db, make_user, world, on):
    ana, col, *_ = _village(db, make_user, world)

    def rows(uid):
        return sorted(db.query(CoauthorKey.key).filter(CoauthorKey.user_id == uid).all())

    assert rows(ana.id) == [("x1",), ("x2",), ("x3",)]  # her own key is not her co-author
    world.works[ana.id] = [_work("p9", A_ID, "x9")]
    _refresh(db, ana)
    assert rows(ana.id) == [("x9",)]
    before = sorted(db.query(CoauthorKey.user_id, CoauthorKey.key, CoauthorKey.norm).all())
    db.query(CoauthorKey).delete()
    assert coauthor_index.rebuild(db, batch=2) == 6
    assert sorted(db.query(CoauthorKey.user_id, CoauthorKey.key, CoauthorKey.norm).all()) == before
    assert ("https://orcid.org/" + A_ID, A_ID) in {(k, n) for _, k, n in before}  # stored as written, plus bare form
    api.delete_user_data(db, col.id)
    assert rows(col.id) == []
    col.status = "deactivated"
    _refresh(db, col)
    assert rows(col.id) == []


def test_index_is_not_read_when_switched_off(db, make_user, world, on, monkeypatch):
    people = _village(db, make_user, world)
    db.query(CoauthorKey).delete()  # as on a server whose fingerprints are older than the table
    db.commit()
    monkeypatch.setenv(coauthor_index.READ_ENV, "off")
    assert not coauthor_index.enabled()
    assert people[2].id in _ids(db, people[0])  # the scan still finds the shared co-authors


# --- both-direction scoring

def test_mutual_is_off_by_default_and_only_changes_the_order(db, make_user, world, on, monkeypatch):
    people = _village(db, make_user, world)
    extra = [_member(db, make_user, world, f"E{i}", BIOLOGIST if i % 2 else PHYSICIST,
                     [_work(f"e{i}", f"e{i}", "x1")]) for i in range(6)]
    _refresh(db, *extra)
    assert not mutual.enabled()
    before = _ids(db, people[0], limit=50)
    monkeypatch.setenv(mutual.MUTUAL_ENV, "on")
    monkeypatch.setenv(coauthor_index.READ_ENV, "on")
    after = _ids(db, people[0], limit=50)
    assert sorted(after) == sorted(before) and len(after) == len(set(after))


def test_reorder_lets_the_other_view_move_people_but_keeps_the_tail(monkeypatch):
    shelf = ["a", "b", "c", "d", "e"]
    assert mutual._reorder(shelf, {}) == shelf
    assert mutual._reorder(shelf, {"c": 1.0}) == ["c", "a", "b", "d", "e"]  # 0.6 + 0.5 beats 1.0
    assert mutual._reorder(shelf, {"e": 1.0}) == ["a", "b", "e", "c", "d"]  # 0.2 + 0.5: up, not to the top
    monkeypatch.setattr(mutual, "HEAD", 2)
    assert mutual._reorder(shelf, {"e": 1.0}) == shelf  # beyond the head: untouched
    assert mutual._reorder(["a"], {"a": 1.0}) == ["a"]


def test_text_view_asks_where_the_viewer_stands_for_the_other_person(db, make_user, world, on, monkeypatch):
    ana = _member(db, make_user, world, "Ana", PHYSICIST)
    twin = _member(db, make_user, world, "Twin", PHYSICIST)
    far = _member(db, make_user, world, "Far", STRING_THEORIST)
    far_twin = _member(db, make_user, world, "FarTwin", STRING_THEORIST)
    _refresh(db, ana, twin, far, far_twin)
    fps = {u.id: get_fingerprint(db, u.id) for u in (twin, far)}
    view = mutual.text_view(db, ana.id, fps)
    assert view[twin.id] == 1.0  # Ana is the twin's nearest member
    assert 0.0 < view[far.id] < 1.0  # for Far, someone else comes first
    monkeypatch.setattr(mutual, "K_NEAREST", 1)
    assert mutual.text_view(db, ana.id, fps) == {twin.id: 1.0}  # not among Far's nearest: no credit


def test_vector_index_switch_gives_the_same_view(db, make_user, world, on, monkeypatch):
    """AGORA_MATCHING_VECTOR_INDEX=on: one query for everybody, through the index of migration c4e8a2d7f9b1 (created
    here, as the test schema is built without migrations). Without Postgres + pgvector the switch does nothing."""
    from sqlalchemy import text

    from agora.core import db as coredb

    people = [_member(db, make_user, world, f"P{i}", p) for i in range(3) for p in (PHYSICIST, BIOLOGIST, STRING_THEORIST)]
    _refresh(db, *people)
    fps = {u.id: get_fingerprint(db, u.id) for u in people[1:]}
    assert not mutual.vector_index_enabled()
    before = mutual.text_view(db, people[0].id, fps)
    lists = service.suggestions(db, people[0].id)
    postgres = db.get_bind().dialect.name == "postgresql" and coredb.PGVECTOR
    if postgres:
        db.execute(text("CREATE INDEX vidx ON matching_fingerprints USING hnsw ((vector::halfvec(256)) halfvec_cosine_ops)"))
        db.execute(text("SET LOCAL enable_seqscan = off"))
        dist = "SELECT user_id FROM matching_fingerprints ORDER BY vector{} <=> (SELECT vector{} FROM matching_fingerprints LIMIT 1) LIMIT 9"
        plans = ["\n".join(db.execute(text("EXPLAIN " + dist.format(c, c))).scalars()) for c in ("", "::halfvec(256)")]
        assert ["vidx" in p for p in plans] == [False, True]  # the ordinary queries cannot use it, so they stay exact
    monkeypatch.setenv(mutual.VECTOR_INDEX_ENV, "on")
    after = mutual.text_view(db, people[0].id, fps)
    # Members with the same text tie; a tie may be broken either way.
    assert after.keys() == before.keys() and all(abs(after[u] - before[u]) <= 2 / mutual.K_NEAREST + 1e-9 for u in before)
    assert service.suggestions(db, people[0].id) == lists  # and nothing else reads the switch
    if postgres:
        db.rollback()


def test_network_view_ranks_a_hub_below_a_person_with_few_links(db, make_user, world, on, monkeypatch):
    ana = _member(db, make_user, world, "Ana", PHYSICIST, [_work("p1", "ana", "x1")])
    hub = _member(db, make_user, world, "Hub", ECONOMIST, [_work("h", "hub", "x1", *[f"k{i}" for i in range(5)])])
    quiet = _member(db, make_user, world, "Quiet", ECONOMIST, [_work("q", "q", "x1")])
    crowd = [_member(db, make_user, world, f"C{i}", BIOLOGIST, [_work(f"c{i}", f"c{i}", f"k{i}")]) for i in range(5)]
    _refresh(db, ana, hub, quiet, *crowd)
    aa, _, _ = network.network_candidates(db, get_fingerprint(db, ana.id), {ana.id})
    assert aa[hub.id] == aa[quiet.id]  # the same shared co-author: equal for the viewer
    monkeypatch.setenv(coauthor_index.READ_ENV, "off")
    assert mutual.network_view(db, aa, [hub.id, quiet.id]) == {}  # needs the index
    monkeypatch.setenv(coauthor_index.READ_ENV, "on")
    mass = coauthor_index.hub_mass(db, [hub.id, quiet.id])
    assert mass[hub.id] > mass[quiet.id] > 0.0
    view = mutual.network_view(db, aa, [hub.id, quiet.id])
    assert view[quiet.id] == 1.0 and view[hub.id] == 0.5


# --- exposure cap

def test_cap_is_off_by_default_and_then_nothing_is_stored(db, make_user, world, on):
    people = _village(db, make_user, world)
    assert exposure.cap() == 0
    assert _ids(db, people[0])
    assert db.query(Exposure).count() == 0 and db.query(ExposureCounted).count() == 0


def test_capped_person_waits_behind_the_others_and_is_never_removed(db, make_user, world, on, monkeypatch):
    monkeypatch.setenv(exposure.CAP_ENV, "1")
    ana = _member(db, make_user, world, "Ana", PHYSICIST)
    twin = _member(db, make_user, world, "Twin", PHYSICIST)
    bio = _member(db, make_user, world, "Bio", BIOLOGIST)
    eco = _member(db, make_user, world, "Eco", ECONOMIST)
    _refresh(db, ana, twin, bio, eco)
    assert _ids(db, ana, limit=1) == [twin.id]
    assert {(e.user_id, e.shown) for e in db.query(Exposure)} == {(twin.id, 1)}
    assert _ids(db, ana, limit=1) == [bio.id]  # Twin reached the cap: the next person takes the place
    assert db.query(Exposure).count() == 1  # a second look in the same week is not counted again
    assert _ids(db, eco, limit=3)[-1] == twin.id and len(_ids(db, eco, limit=3)) == 3  # last, but still there
    world.block(ana.id, bio.id)
    world.block(ana.id, eco.id)
    assert _ids(db, ana, limit=1) == [twin.id]  # nobody else left: the capped person is shown


def test_counts_hold_no_viewer_and_follow_export_delete_and_purge(db, make_user, world, on, monkeypatch):
    monkeypatch.setenv(exposure.CAP_ENV, "5")
    ana = _member(db, make_user, world, "Ana", PHYSICIST)
    twin = _member(db, make_user, world, "Twin", PHYSICIST)
    _refresh(db, ana, twin)
    week = exposure.week_of()
    assert _ids(db, ana) == [twin.id] and _ids(db, twin) == [ana.id]
    assert {c.name for c in Exposure.__table__.columns} == {"id", "user_id", "week", "shown"}
    assert {c.name for c in ExposureCounted.__table__.columns} == {"id", "user_id", "week"}
    assert api.export_user_data(db, twin.id)["shown_in_lists"] == {week: 1}
    assert not exposure.record(db, ana.id, [twin.id])  # same viewer, same week
    db.add(Exposure(user_id=twin.id, week="2020-W01", shown=3))
    db.add(ExposureCounted(user_id="gone", week="2020-W01"))
    db.flush()
    assert exposure.purge(db) == {"deleted": 1}
    assert api.export_user_data(db, twin.id)["shown_in_lists"] == {week: 1}
    api.delete_user_data(db, twin.id)
    assert db.query(Exposure).filter(Exposure.user_id == twin.id).count() == 0
    assert db.query(ExposureCounted).filter(ExposureCounted.user_id == twin.id).count() == 0


def test_bad_cap_value_means_no_cap(monkeypatch):
    for value in ("", "many", "-3"):
        monkeypatch.setenv(exposure.CAP_ENV, value)
        assert exposure.cap() == 0


# --- people you already publish with

def test_colleagues_list_shows_co_authors_from_either_side_and_nobody_else(client, db, make_user, world, on):
    ana, col, two, *_ = _village(db, make_user, world)
    # The other direction: Dee imported nothing, but her sign-in ORCID iD is in Ana's own record.
    dee = _member(db, make_user, world, "Dee", ECONOMIST, orcid="0000-0002-9079-593X")
    world.works[ana.id].append(_work("p7", A_ID, "0000-0002-9079-593x"))
    _refresh(db, ana, dee)
    items = client.get("/v1/matching/colleagues", headers=auth(ana)).json()["items"]
    assert {i["user_id"] for i in items} == {col.id, dee.id}
    assert {i["shelf"] for i in items} == {"known_colleague"} and all(i["display_name"] for i in items)
    cards = service.suggestions(db, ana.id)  # in the suggestions they stay set aside: fill-in places only, last
    assert [c["shelf"] for c in cards if c["user_id"] in (col.id, dee.id)] == ["known_colleague"] * 2
    assert {c["user_id"] for c in cards[-2:]} == {col.id, dee.id}
    assert [c["user_id"] for c in colleagues.cards(db, col.id)] == [ana.id]
    assert colleagues.cards(db, two.id) == []


def test_colleagues_list_is_empty_in_classic_mode_and_without_identity(client, db, make_user, world, monkeypatch):
    monkeypatch.setenv(network.MODE_ENV, "network")
    ana, *_ = _village(db, make_user, world)
    assert colleagues.cards(db, ana.id)
    monkeypatch.setattr("agora.modules.matching.deps.own_author_keys", lambda db, uid: None)
    assert colleagues.cards(db, ana.id) == []  # integrations not answering: identity unknown, fail safe
    monkeypatch.undo()
    monkeypatch.setenv(network.MODE_ENV, "classic")
    assert client.get("/v1/matching/colleagues", headers=auth(ana)).json() == {"items": []}
    assert client.get("/v1/matching/colleagues").status_code == 401


def test_colleagues_list_keeps_the_hard_rules_and_hides_hidden_profiles(db, make_user, world, on, monkeypatch):
    ana, col, *_ = _village(db, make_user, world)
    assert [c["user_id"] for c in colleagues.cards(db, ana.id)] == [col.id]
    world.visible[col.id] = {}  # Ana may see nothing of Col: he is not linked to her record
    assert colleagues.cards(db, ana.id) == []
    del world.visible[col.id]
    for rule in ("block", "pending", "connect"):
        if rule == "block":
            world.block(col.id, ana.id)
        elif rule == "pending":
            world.blocks.clear()
            world.pending.add((col.id, ana.id))
        else:
            world.pending.clear()
            world.connect(ana.id, col.id)
        assert colleagues.cards(db, ana.id) == [], rule
    world.connections.clear()
    monkeypatch.setenv(coauthor_index.READ_ENV, "on")
    assert [c["user_id"] for c in colleagues.cards(db, ana.id)] == [col.id]  # same answer from the index


# --- Missing Volume shelf and evidence on cards

STATS = {"fields": ["Statistics"], "methods": ["bayesian hierarchical model", "survival analysis"], "topics": ["biostatistics"],
         "bio": "Statistician building bayesian hierarchical model code for clinical trial survival analysis.",
         "goals": ["collaborator"], "languages": ["en"]}
MOUSE = {"fields": ["Neuroscience"], "methods": ["mouse model"], "topics": ["memory"],
         "bio": "Neuroscientist studying memory with a mouse model.", "goals": ["collaborator"], "languages": ["en"]}


def _lab(db, make_user, world, n_fill: int = 6):
    """Ana (physicist) asks for a bayesian hierarchical model; Sta offers it; Mo only shares the word "model"."""
    ana = _member(db, make_user, world, "Ana", PHYSICIST | {"open_questions": ["Who can fit a bayesian hierarchical model to tracking data?"]})
    sta = _member(db, make_user, world, "Sta", STATS)
    mo = _member(db, make_user, world, "Mo", MOUSE)
    fill = [_member(db, make_user, world, f"F{i}", PHYSICIST if i % 2 else BIOLOGIST) for i in range(n_fill)]
    world.matchable = None
    _refresh(db, ana, sta, mo, *fill)
    return ana, sta, mo, fill


def test_missing_volume_takes_the_third_place_unless_switched_off(db, make_user, world, on, monkeypatch):
    from agora.modules.matching import missing

    ana, sta, mo, _ = _lab(db, make_user, world)
    assert get_fingerprint(db, ana.id).needs  # open questions reach the fingerprint
    monkeypatch.setenv(missing.MV_ENV, "off")
    before = service.suggestions(db, ana.id, limit=5)
    assert not missing.enabled() and all(c["shelf"] != "missing_volume" for c in before)
    assert sta.id not in [c["user_id"] for c in before[:3]]  # far in wording: not near the top by text
    monkeypatch.delenv(missing.MV_ENV)
    after = service.suggestions(db, ana.id, limit=5)
    assert (after[2]["user_id"], after[2]["shelf"]) == (sta.id, "missing_volume")
    assert "bayesian hierarchical model, which you asked about" in after[2]["why"]
    assert [c["user_id"] for c in after[:2]] == [c["user_id"] for c in before[:2]]  # the others keep their order
    assert all(c["shelf"] != "missing_volume" for c in after if c["user_id"] == mo.id)  # "mouse model" is no match
    assert len(after) == 5 and len({c["user_id"] for c in after}) == 5


def test_missing_volume_works_from_the_other_side_and_keeps_hard_rules(db, make_user, world, on, monkeypatch):
    from agora.modules.matching import missing

    monkeypatch.setenv(missing.MV_ENV, "on")
    ana, sta, _, _ = _lab(db, make_user, world)
    cards = service.suggestions(db, sta.id, limit=5)  # Sta has what Ana asked about
    assert [c["shelf"] for c in cards if c["user_id"] == ana.id] == ["missing_volume"]
    world.block(sta.id, ana.id)
    assert sta.id not in _ids(db, ana) and ana.id not in _ids(db, sta)


def test_missing_volume_names_nothing_the_viewer_may_not_see(db, make_user, world, on, monkeypatch):
    from agora.modules.matching import missing

    monkeypatch.setenv(missing.MV_ENV, "on")
    ana, sta, _, _ = _lab(db, make_user, world)
    world.visible[sta.id] = {"career_stage": "postdoc"}  # methods are for matching only
    card = next(c for c in service.suggestions(db, ana.id, limit=5) if c["user_id"] == sta.id)
    assert card["shelf"] == "missing_volume" and "bayesian" not in str(card)
    world.visible[sta.id] = {}  # nothing visible at all: no shelf label either
    card = next(c for c in service.suggestions(db, ana.id, limit=5) if c["user_id"] == sta.id)
    assert card["shelf"] == "same_shelf" and "bayesian" not in str(card)


def test_place_gives_every_fifth_place_and_never_repeats():
    from agora.modules.matching import missing

    picks = [(f"p{i}", "same_shelf") for i in range(10)]
    out = missing.place(picks, ["m1", "p4", "m2", "bad", "m3"], 10, lambda u: u != "bad")
    assert [u for u, _ in out] == ["p0", "p1", "m1", "p2", "p3", "p4", "p5", "m2", "p6", "p7"]
    assert dict(out)["p4"] == "missing_volume" and dict(out)["m2"] == "missing_volume" and dict(out)["p0"] == "same_shelf"
    assert missing.place(picks, [], 10, lambda u: True) == picks
    assert [u for u, _ in missing.place([], ["m1"], 3, lambda u: True)] == ["m1"]


def test_evidence_can_be_switched_off_and_lists_only_what_the_viewer_may_see(db, make_user, world, monkeypatch):
    from agora.modules.matching import evidence

    monkeypatch.setenv(network.MODE_ENV, "classic")
    ana = _member(db, make_user, world, "Ana", PHYSICIST | {"methods": [*PHYSICIST["methods"], "optical tweezers"],
                                                          "open_questions": ["Who can fit a bayesian hierarchical model?"]},
                  [_work("p1", "ana", "x1", "x2")])
    bio = _member(db, make_user, world, "Bio", BIOLOGIST | {"methods": [*BIOLOGIST["methods"], "bayesian hierarchical model"],
                                                           "open_questions": ["Looking for optical tweezers time"]},
                  [_work("p2", "bio", "x1", "x2")])
    _refresh(db, ana, bio)
    monkeypatch.setenv(evidence.EVIDENCE_ENV, "off")
    assert "evidence" not in service.suggestions(db, ana.id)[0]
    monkeypatch.delenv(evidence.EVIDENCE_ENV)
    items = service.suggestions(db, ana.id)[0]["evidence"]
    kinds = [i["kind"] for i in items]
    assert kinds == ["coauthors", "methods", "offers", "wants"] and len(items) <= evidence.MAX_ITEMS
    assert items[0]["text"] == "You share 2 co-authors"
    assert "bayesian hierarchical model, which you asked about" in items[2]["text"]
    assert items[3]["text"] == "They asked about optical tweezers, which you work with"
    world.visible[bio.id] = {"methods": ["single-particle tracking"]}  # one method shown, questions not
    items = service.suggestions(db, ana.id)[0]["evidence"]
    assert [i["kind"] for i in items] == ["coauthors", "methods"] and "tweezers" not in str(items)
    world.visible[bio.id] = {}
    assert service.suggestions(db, ana.id)[0]["evidence"] == []

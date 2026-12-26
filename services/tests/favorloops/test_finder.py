import random
import time

from agora.modules.favorloops import api, graph, service
from agora.modules.favorloops.graph import Node


def node(i, u, tags=("x",), cat="skill", hours=1.0, vec=(1.0, 0.0), region="", remote=True):
    return Node(i, u, cat, frozenset(tags), hours, graph.band_for(hours), region, remote, vec)


def never(a, b):
    return False


def random_nodes(rng, prefix, n, users, dim=16):
    out = []
    for i in range(n):
        vec = [rng.gauss(0, 1) for _ in range(dim)]
        out.append(node(f"{prefix}{i}", f"u{rng.randrange(users)}", rng.sample("abcdefgh", 2),
                        rng.choice(["skill", "compute", "other"]), rng.choice([1.0, 4.0, 10.0]), tuple(vec),
                        rng.choice(["", "Town", "city"]), rng.random() < 0.7))
    return out


def test_array_scoring_follows_the_pairwise_rules():
    rng = random.Random(1)
    offers, needs = random_nodes(rng, "o", 60, 40), random_nodes(rng, "n", 60, 40)
    got = {(e.giver, e.receiver): e.score for e in graph.build_edges(offers, needs, never, top_k=1000)}
    want: dict = {}
    for o in offers:
        for n in needs:
            s = graph.edge_score(o, n)
            if s is not None:
                key = (o.user_id, n.user_id)
                want[key] = max(want.get(key, 0), round(s, 6))
    assert got.keys() == want.keys()
    assert all(abs(got[k] - want[k]) < 1e-5 for k in got)


def test_in_person_needs_the_same_named_place():
    assert graph.edge_score(node("o", "A", remote=False), node("n", "B")) is None
    assert graph.edge_score(node("o", "A", region="Town"), node("n", "B", region="town", remote=False)) is not None
    assert graph.edge_score(node("o", "A", region="Town"), node("n", "B", region="City", remote=False)) is None


def test_skipped_pairings_are_not_used():
    offers, needs = [node("o", "A")], [node("n", "B")]
    assert graph.build_edges(offers, needs, never, frozenset({("o", "n")})) == []


def test_thousands_of_listings_finish_quickly_and_use_each_person_once():
    rng = random.Random(2)
    offers, needs = random_nodes(rng, "o", 3000, 2000), random_nodes(rng, "n", 3000, 2000)
    start = time.perf_counter()
    loops = graph.select_loops(graph.build_edges(offers, needs, never))
    assert time.perf_counter() - start < 60  # a few seconds in practice; generous for a busy machine
    users = [u for lp in loops for u in lp.users]
    assert len(users) == len(set(users)) and len(users) > 500  # about 1200 of the 2000 have both
    for lp in loops:
        assert 2 <= len(lp.edges) <= graph.MAX_SIZE
        assert all(lp.edges[i].receiver == lp.edges[(i + 1) % len(lp.edges)].giver for i in range(len(lp.edges)))


def test_identical_listings_spread_across_partners():
    offers = [node(f"o{i}", f"u{i}") for i in range(300)]
    needs = [node(f"n{i}", f"u{i}") for i in range(300)]
    loops = graph.select_loops(graph.build_edges(offers, needs, never))
    assert sum(len(lp.edges) for lp in loops) > 150


def test_later_rounds_serve_people_whose_first_choice_was_taken(db, make_user, add):
    """Many people want one helper's skill and offer the same thing back: one run still pairs others."""
    people = [make_user() for _ in range(30)]
    for i, u in enumerate(people):
        add(u, "offer", i % 2)
        add(u, "need", (i + 1) % 2)
    db.commit()
    ids = api.find_loops(db)
    assert sum(service.loop_view(db, i, _member(db, i))["size"] for i in ids) >= 28


def _member(db, loop_id):
    from agora.modules.favorloops.loops import members_of

    return members_of(db, loop_id)[0].user_id


def test_two_runs_cannot_reserve_the_same_item(db, ring):
    from agora.modules.favorloops import finder
    from agora.modules.favorloops.models import FLItem

    (a, *_), _lid = ring()
    taken = service.my_items(db, a.id)[0]["id"]
    assert finder._claim(db, [taken]) is False
    assert db.get(FLItem, taken).status == "reserved"

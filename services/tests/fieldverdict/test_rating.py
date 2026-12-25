from agora.modules.fieldverdict import rating


def test_bt_orders_models():
    votes = [("a", "b", 1.0)] * 8 + [("a", "b", 0.0)] * 2 + [("b", "c", 1.0)] * 8 + [("b", "c", 0.0)] * 2
    s = rating.fit(votes)
    assert s["a"] > s["b"] > s["c"]
    assert abs(s["a"] - 2 * s["b"] + s["c"]) < 30  # two equal steps
    ci = rating.bootstrap([rating.tally([v]) for v in votes], n=50)
    assert ci["a"][0] <= s["a"] + 1 and ci["a"][1] >= s["a"] - 1


def test_bt_handles_unbeaten_and_ties():
    s = rating.fit([("a", "b", 1.0)] * 5)
    assert all(abs(v) < 5000 for v in s.values()) and s["a"] > s["b"]
    t = rating.fit([("a", "b", 0.5)] * 6)
    assert abs(t["a"] - t["b"]) < 1e-6
    assert rating.fit([]) == {} == rating.bootstrap([])


def test_scale_means_what_it_says():
    s = rating.fit([("a", "b", 1.0)] * 9000 + [("a", "b", 0.0)] * 1000)  # wins 9 of 10: 400*log10(9) = 382
    assert abs((s["a"] - s["b"]) - 381.7) < 2


def test_side_does_not_matter():
    assert rating.fit([("a", "b", 1.0), ("b", "a", 0.0)]) == rating.fit([("a", "b", 1.0)] * 2)


def test_uncertainty_follows_the_number_of_judges_not_votes():
    votes = [("a", "b", 1.0)] * 6 + [("a", "b", 0.0)] * 4
    many = rating.bootstrap([rating.tally([v]) for v in votes * 10])
    few = rating.bootstrap([rating.tally([v] * 10) for v in votes])

    def width(ci):
        return ci["a"][1] - ci["a"][0]

    assert width(few) > 2 * width(many)


def test_main_component_and_rank_range():
    pairs = rating.tally([("a", "b", 1.0), ("b", "c", 1.0), ("x", "y", 1.0)])
    assert rating.main_component(pairs) == {"a", "b", "c"}
    ci = {"a": (10, 20), "b": (15, 25), "c": (0, 5)}
    assert rating.rank_range("a", ci) == (1, 2) and rating.rank_range("c", ci) == (3, 3)

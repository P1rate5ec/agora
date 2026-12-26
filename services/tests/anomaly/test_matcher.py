"""The matcher itself: reading words and numbers, the two gates, and the measured numbers the README quotes."""
import json
from pathlib import Path

import pytest

from agora.modules.anomaly import compare as cp
from agora.modules.anomaly import evaluate, normalise
from agora.modules.anomaly import signature as sg

from .helpers import BASE, REWORDED

FIXTURES = Path(__file__).parent / "fixtures"


def load(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def same(a, b, **kw):
    return cp.compare(sg.build(a), sg.build(b), **kw)


def words(text):
    return set(normalise.meaning(normalise.numbers(normalise.fold(text))[1])[0])


@pytest.mark.parametrize(("a", "b"), [
    ("The bands increased", "band"), ("Escherichia coli", "E. coli"), ("HEK-293T cells", "human embryonic kidney 293 cells"),
    ("LiFePO4", "lithium iron phosphate"), ("without light", "in the dark"), ("fertiliser", "fertilizers")])
def test_different_wordings_become_the_same_words(a, b):
    assert words(a) == words(b) != set()


def test_a_not_covers_only_the_next_words():
    toks, way, flat = normalise.meaning(normalise.fold("the signal did not increase, hydrogen was present"))
    assert way == 0 and flat and "hydrogen" in toks
    assert "not_hydrogen" in words("no hydrogen in the flask") and "hydrogen" in words("hydrogen in the flask")


@pytest.mark.parametrize(("text", "dim", "value"), [
    ("at 37 °C", "temperature", 310.15), ("37 degrees", "temperature", 310.15), ("4.2 K", "temperature", 4.2),
    ("room temperature", "temperature", 294), ("minus 20 C", "temperature", 253.15), ("100 µM", "molar", 1e-4),
    ("100 μm", "length", 1e-4), ("0.5 mM", "molar", 5e-4), ("pH 7.4", "ph", 7.4), ("24-hour", "time", 86400), ("1,500 m", "length", 1500)])
def test_units(text, dim, value):
    found, _rest = normalise.numbers(normalise.fold(text))
    assert found[dim] == [pytest.approx(value)]


def test_names_with_digits_are_not_quantities():
    assert normalise.numbers(normalise.fold("316L steel, CIFAR-10"))[0] == {}
    assert "316l" in words("316L steel")


@pytest.mark.parametrize(("text", "direction", "ratio"), [
    ("2x", "up", 1), ("twofold", "up", 1), ("+100%", "up", 1), ("50%", "down", 1), ("halved", "down", 1), ("factor of 4", "up", 2),
    ("ten times", "up", 3.3219), ("a quarter", "up", 0.3219), ("to a quarter", "down", 2)])
def test_sizes(text, direction, ratio):
    assert sg.size_of(text, "", direction)["ratio"] == pytest.approx(ratio, abs=1e-3)


def test_a_reworded_result_matches_and_says_why():
    r = same(BASE, REWORDED)
    assert r.match and set(r.same()) >= {"system", "method", "quantity", "direction", "size"}


@pytest.mark.parametrize(("change", "why"), [
    ({"direction": "down"}, "direction"), ({"system": "HeLa cell line"}, "system"), ({"quantity": "tubulin band intensity"}, "swapped"),
    ({"conditions": "4 C, serum starved 24 h, MEK inhibitor"}, "conditions"), ({"magnitude": "100x"}, "size"),
    ({"system": "HEK293 knockout cell line", "conditions": "MEK inhibitor"}, None),
    ({"observed": "the plate reader lamp was broken that day"}, "story")])
def test_one_wrong_fact_is_enough_to_refuse(change, why):
    r = same(BASE, {**BASE, **change})
    assert (r.failed == why and not r.match) if why else r.match


def test_wild_type_is_not_knockout():
    r = same({**BASE, "system": "HEK293 wild type"}, {**BASE, "system": "HEK293 knockout"})
    assert r.failed == "contrast"


def test_opposites_never_match_however_alike_the_texts_are():
    down = {**BASE, "direction": "down"}
    assert not same(BASE, down, cosine=1.0, cosine_min=0.5).match
    assert not same({**BASE, "direction": "shifted", "observed": "the band moved to longer lengths"},
                    {**BASE, "direction": "shifted", "observed": "the band moved to shorter lengths"}, cosine=1.0, cosine_min=0.5).match


def test_the_inverse_quantity_the_other_way_round_is_the_same_result():
    a = {**BASE, "quantity": "electrical conductivity"}
    b = {**BASE, "quantity": "electrical resistivity"}
    assert same(a, {**b, "direction": "down"}).match
    assert same(a, b).failed == "direction"


def test_other_names_bridge_two_vocabularies():
    a = {**BASE, "system": "NdFeB magnet", "quantity": "coercivity"}
    b = {**BASE, "system": "neodymium iron boron magnet", "quantity": "coercivity"}
    assert not same(a, b).match
    assert same({**a, "other_names": "neodymium iron boron"}, b).match and same(a, {**b, "other_names": "NdFeB"}).match


def test_model_numbers_tell_two_alloys_apart():
    assert not same({**BASE, "system": "aluminium 6061"}, {**BASE, "system": "aluminium 7075"}).match


def test_meaning_only_counts_for_a_measured_model(monkeypatch):
    assert cp.meaning_min("") is None and cp.meaning_min("some/unmeasured-model@256") is None
    assert cp.meaning_min("nomic-ai/nomic-embed-text-v1.5@256") == 0.93
    monkeypatch.setenv("AGORA_ANOMALY_THRESHOLD", "0.97")
    assert cp.meaning_min("some/unmeasured-model@256") == 0.97 and cp.meaning_min("") is None
    other = {**REWORDED, "observed": "surprisingly intense readout"}
    assert same(BASE, other).failed == "story"
    assert same(BASE, other, cosine=0.95, cosine_min=0.93).match and not same(BASE, other, cosine=0.92, cosine_min=0.93).match


def test_scrambled_words_compare_exactly_like_plain_ones():
    for a, b in ((BASE, REWORDED), (BASE, {**BASE, "direction": "down"}), (BASE, {**BASE, "system": "HeLa cells"})):
        plain = same(a, b)
        coded = sg.from_json(json.loads(json.dumps(sg.to_json(sg.scrambled(sg.build(b))))))
        mixed = cp.compare(sg.build(a), coded)
        assert (mixed.match, mixed.failed, mixed.parts) == (plain.match, plain.failed, plain.parts)
        assert not any(w in json.dumps(sg.to_json(coded)) for w in ("erk", "hek", "inhibitor"))


def test_signatures_match_the_shared_fixture():
    """The browser builds the same signatures (web/src/lib/anomaly/__tests__/signature.test.ts reads the same file)."""
    for row in load("signatures.json"):
        assert json.loads(json.dumps(sg.to_json(sg.scrambled(sg.build(row["entry"]))))) == row["signature"]


def test_labelled_pairs_used_for_tuning():
    r = evaluate.score(load("pairs.json"), "dev", evaluate.by_words)
    assert r["should_match"] >= 60 and r["near_misses"] >= 200
    assert r["precision"] >= 0.97 and r["recall"] >= 0.55, r["wrong"]


def test_pairs_written_after_tuning():
    """Written after the matcher was finished and never tuned on; the README quotes these numbers. Do not get worse."""
    r = evaluate.score(load("pairs_unseen.json"), "unseen", evaluate.by_words)
    assert r["should_match"] == 12 and r["near_misses"] == 36
    assert r["false_matches"] <= 2 and r["true_matches"] >= 5, r["wrong"]

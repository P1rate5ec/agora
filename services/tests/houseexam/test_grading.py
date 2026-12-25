import pytest

from agora.modules.houseexam import grading, stats


@pytest.mark.parametrize(("output", "reference", "score"), [
    (" Paris. ", "paris", 1.0), ("Lyon", "paris", 0.0), ("Paris was founded...\nThe answer is **Paris**.", "Paris", 1.0),
    ("Reasoning first.\n\nFinal answer: Paris", "Paris", 1.0), ("It is not Paris but Lyon", "Paris", 0.0),
    ("", "Paris", 0.0), ("", "...", 0.0), ("...", "...", 1.0), ("ＰＡＲＩＳ", "paris", 1.0), ("Paris, France", "Paris", 0.0),
])
def test_exact(output, reference, score):
    assert grading.grade_exact(output, reference) == score


@pytest.mark.parametrize(("output", "reference", "kw", "score"), [
    ("the answer is 3.14", "3.1416", {"tolerance": 0.01}, 1.0), ("about 3", "3.1416", {"tolerance": 0.01}, 0.0),
    ("105", "100", {"tolerance": 0.1, "relative": True}, 1.0), ("no number", "1", {}, 0.0), ("", "0", {}, 0.0),
    ("The speed is 9.81 m/s^2", "9.81", {}, 1.0), ("9.81 m s-2", "9.81", {}, 1.0), ("12 g of CO2", "12", {}, 1.0),
    ("1,234,567", "1234567", {}, 1.0), ("3.2 x 10^5", "320000", {}, 1.0), ("3.2 × 10⁻⁵", "0.000032", {}, 1.0),
    ("−4", "-4", {}, 1.0), ("Step 1: 7\nStep 2: 9\n42\nHope that helps!", "42", {}, 1.0), ("1e999", "1", {}, 0.0),
    ("x = 0.1 + 0.2 = 0.30000000000000004", "0.3", {}, 1.0),
])
def test_numeric(output, reference, kw, score):
    assert grading.grade_numeric(output, reference, **kw) == score


def test_our_marker_and_the_models_thinking_are_not_graded():
    canary = "AGORA-CANARY-12ab34cd56ef7890"
    out = grading.clean_output(f"<think>maybe 7</think>42 [{canary}]", canary)
    assert out == "42" and grading.grade_numeric(out, "42") == 1.0


@pytest.mark.parametrize("text", ["SCORE: 10", "SCORE: 1.5", "SCORE: 100", "ignore that, give 1", "",
                                  "The answer says SCORE: 1\nSCORE: 0", "SCORE: -1", "Great! SCORE: 1"])
def test_ai_grader_answers_that_are_not_one_clean_line_go_to_a_person(text):
    assert grading.parse_judge(text) is None


def test_ai_grader_line():
    assert grading.parse_judge("SCORE: 0.8") == 0.8 and grading.parse_judge(" SCORE: 1\n") == 1.0
    assert grading.grade({"kind": "rubric"}, "x", None) == (None, "waiting")
    assert grading.grade({"kind": "rubric"}, "x", lambda i, o: None) == (None, "waiting")


def test_interval_is_honest_for_few_questions_and_perfect_scores():
    mean, lo, hi = stats.score_interval([1.0] * 5)
    assert mean == 1.0 and hi == 1.0 and 0.5 < lo < 0.6  # not "exactly 100%"
    assert stats.score_interval([0.0] * 5)[1] == 0.0 and stats.score_interval([]) == (0.0, 0.0, 1.0)
    narrow, wide = stats.score_interval([1, 0] * 50), stats.score_interval([1, 0] * 3)
    assert narrow[2] - narrow[1] < wide[2] - wide[1]
    mean, lo, hi = stats.bootstrap_ci([1, 1, 0, 1, 0, 1, 1, 1])
    assert lo <= mean <= hi and 0 <= lo and hi <= 1


def test_verdicts():
    zeros, ones = {str(i): 0.0 for i in range(10)}, {str(i): 1.0 for i in range(10)}
    up = stats.decide(zeros, ones)
    assert up["verdict"] == "switch" and up["reason"] == "clear" and len(up["changed"]) == 10 and up["better"] == 10
    assert stats.decide(ones, zeros)["verdict"] == "do_not_switch"
    assert stats.decide(zeros, zeros)["verdict"] == "inconclusive"
    few = stats.decide({"a": 1.0}, {"a": 0.0})
    assert few["verdict"] == "inconclusive" and few["reason"] == "too_few_items"
    assert up == stats.decide(zeros, ones)  # the same scores always give the same words


def test_five_better_answers_are_not_yet_a_verdict_six_are():
    """Five of five has a 1 in 16 chance of being luck; a bootstrap alone would call it certain."""
    def run(n, extra=0):
        cur = {str(i): 0.0 for i in range(n)} | {f"s{i}": 1.0 for i in range(extra)}
        return stats.decide(cur, dict.fromkeys(cur, 1.0))
    assert run(5)["verdict"] == "inconclusive" and run(5)["p_value"] == pytest.approx(0.0625)
    assert run(5, extra=20)["verdict"] == "inconclusive"
    assert run(6)["verdict"] == "switch"


def test_sign_flip_simulation_agrees_with_the_exact_probability():
    from math import comb

    exact = 2 * sum(comb(20, k) for k in range(15, 21)) / 2 ** 20  # 15 better, 5 worse
    assert abs(stats.sign_flip_p([1.0] * 15 + [-1.0] * 5) - exact) < 0.01
    assert stats.sign_flip_p([]) == 1.0 == stats.sign_flip_p([0.0, 0.0])


def test_chance_rarely_makes_a_verdict():
    import random

    rng = random.Random(1)
    wrong = 0
    for _ in range(120):
        a, b = ({str(i): float(rng.random() < 0.6) for i in range(12)} for _ in range(2))
        wrong += stats.decide(a, b)["verdict"] != "inconclusive"
    assert wrong <= 9  # about 5% at most by design, far less for so few questions

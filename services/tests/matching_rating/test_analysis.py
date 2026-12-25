"""The analysis against made-up raters whose preferences are known: it finds a real difference, and does not
report one when there is none."""
from __future__ import annotations

import copy
import json
import re
import shutil
from pathlib import Path

import pytest
from matching_rating import analyze, cli, report, rule, simulate, stats


def verdicts(result: dict) -> list[str]:
    return [c["verdict"] for c in result["primary"]]


def test_planted_preferences_are_recovered(key) -> None:
    truth = simulate.true_shares(key)
    seen = {a: [] for a in rule.ARMS}
    inside, found, total = 0, 0, 0
    for seed in range(30):
        result = analyze.analyze(key, simulate.simulate(key, "planted", seed), secondary=False)
        for arm in rule.ARMS:
            seen[arm].append(result["arms"][arm]["useful"])
        c = result["primary"][0]  # current against random
        true_difference = truth["current"] - truth["random"]
        inside += c["lo"] <= true_difference <= c["hi"]
        found += c["verdict"] == "current"
        total += 1
    for arm in rule.ARMS:
        assert abs(sum(seen[arm]) / total - truth[arm]) < 0.03, arm
    assert truth["current"] - truth["random"] > 0.2
    assert found == total and inside >= total - 3


def test_no_winner_is_invented(key, monkeypatch) -> None:
    monkeypatch.setattr(rule, "BOOTSTRAP_REPS", 2000)
    runs, wins, decided = 400, [0, 0], 0
    for seed in range(runs):
        result = analyze.analyze(key, simulate.simulate(key, "null", seed), secondary=False)
        for n, v in enumerate(verdicts(result)):
            wins[n] += v in rule.ARMS
            decided += v != "no_decision"
    assert decided == 2 * runs  # the gates let these through: the test below is of the verdict rule itself
    assert max(wins) / runs <= 0.04  # the rule allows 0.025 per comparison


def test_unsteady_answers_give_no_decision(key) -> None:
    for seed in range(5):
        result = analyze.analyze(key, simulate.simulate(key, "noise", seed))
        assert verdicts(result) == ["no_decision"] * 2 and result["bar"] == "no_decision"
        assert "not steady" in result["quality_problem"]


def test_too_few_raters_give_no_decision(key) -> None:
    results = simulate.simulate(key, "planted", 1)
    few = dict(list(results.items())[: rule.MIN_RATERS - 1])
    result = analyze.analyze(key, few)
    assert verdicts(result) == ["no_decision"] * 2 and result["bar"] == "no_decision"
    assert len(result["missing"]) == len(key["raters"]) - len(few)
    empty = analyze.analyze(key, {})
    assert verdicts(empty) == ["no_decision"] * 2
    assert "NO DECISION" in report.markdown(empty)


def one_rater(arm_lists: dict, items: list[tuple], answers: list[tuple]) -> tuple[dict, analyze.Judged]:
    rows = [{"item_id": f"i{n}", "candidate": c, "arms": [], "repeat_of": r} for n, (c, r) in enumerate(items)]
    raw = {"ratings": [{"item_id": f"i{n}", "rating": v, "known": k, "reason": ""}
                       for n, (v, k) in enumerate(answers)]}
    return {"raters": {"R01": {"arm_lists": arm_lists, "items": rows}}}, analyze.judged(rows, raw)


def test_known_repeated_and_unanswered_people() -> None:
    _, j = one_rater({}, [("a", None), ("b", None), ("c", None), ("d", None), ("e", None), ("a", "i0"), ("e", "i4")],
                     [(5, False), (4, True), (2, False), (0, False), (None, False), (1, True), (3, False)])
    assert j.rating == {"a": 5, "b": 4, "c": 2, "e": 3}  # first answer; the second only when the first is missing
    assert j.known == {"a", "b"} and j.repeats == [(5, 1)]
    people = ["a", "b", "c", "d", "e"]
    assert analyze.arm_value(j, people, "useful") is None  # only c and e are left: too few
    assert analyze.arm_value(j, people, "with_known") == pytest.approx(2 / 4)
    assert analyze.arm_value(j, people, "known_counts_against") == 0.0


def test_exact_sign_flip_and_kappa() -> None:
    assert stats.sign_flip_p([0.1] * 5) == pytest.approx(2 / 32)
    assert stats.sign_flip_p([0.2, -0.2]) == 1.0
    assert stats.consistency([(1, 1), (5, 5), (3, 3)])["weighted_kappa"] == 1.0
    assert stats.consistency([(1, 5), (5, 1)])["weighted_kappa"] < 0


def test_bad_files_are_left_out(key, tmp_path) -> None:
    results = simulate.simulate(key, "planted", 1)
    code, good = next(iter(results.items()))

    def put(name: str, **change) -> None:
        data = copy.deepcopy(good)
        data.update(change)
        (tmp_path / name).write_text(json.dumps(data), encoding="utf-8")

    put("good.json")
    put("other-kit.json", kit_id="kit-000")
    put("no-consent.json", consent={"agreed": False, "on": None})
    put("bad-rating.json", ratings=[{**good["ratings"][0], "rating": 9}])
    put("wrong-item.json", ratings=[{**good["ratings"][0], "item_id": "nope"}])
    put("partial-copy.json", ratings=good["ratings"][:2])
    (tmp_path / "junk.json").write_bytes(b"\xff\xfe{")
    read, warnings = analyze.read_results(key, tmp_path)
    assert list(read) == [code] and len(read[code]["ratings"]) == len(good["ratings"])
    assert len(warnings) == 6


def test_report_and_comments_carry_no_names(key, kit_dir, tmp_path) -> None:
    results = simulate.simulate(key, "planted", 2)
    code = next(iter(results))
    name = key["names"][key["raters"][code]["items"][0]["candidate"]]
    results[code]["ratings"][0]["reason"] = f"Met {name} once, {name.split()[-1]} is great. a@b.example"
    result = analyze.analyze(key, results)
    text = report.markdown(result) + json.dumps(result) + report.comments(key, results)
    for full in key["names"].values():
        assert full not in text
    assert not any(i["candidate"] in text for r in key["raters"].values() for i in r["items"])
    assert "[name]" in text and "a@b.example" not in text and "SYNTHETIC" in text


def test_a_changed_rule_is_reported(key) -> None:
    changed = {**key, "rule_fingerprint": "0" * 64}
    assert "changed after the pages were built" in report.markdown(analyze.analyze(changed, {}))
    assert "changed after" not in report.markdown(analyze.analyze(key, {}))


def test_written_rule_matches_the_code() -> None:
    text = (Path(rule.__file__).parent / "PREREGISTRATION.md").read_text(encoding="utf-8")
    text = " ".join(text.split())
    for wanted in (f"At least {rule.MIN_RATERS} raters", f"at least {rule.MIN_REPEAT_PAIRS} repeated pairs",
                   f"{rule.MIN_SAME_SIDE:.0%} of them", f"at least {rule.MIN_DIFFERENCE * 100:.0f} points",
                   f"below {rule.ALPHA}", f"{(1 - rule.ALPHA) * 100}% bootstrap", f"at least {rule.BAR:.0%}",
                   f"at least {rule.MIN_ITEMS} rated people", f"Rule version {rule.RULE_VERSION}",
                   f"rated {rule.USEFUL_FROM} or 5"):
        assert wanted in text, wanted
    assert re.search(r"Current defaults against random\..*Current defaults against word matching only", text)


def test_made_up_answers_are_refused_for_real_kits(key) -> None:
    with pytest.raises(simulate.SimulationError):
        simulate.simulate({**key, "synthetic": False}, "planted")


def test_commands_end_to_end(kit_dir, tmp_path, capsys) -> None:
    work = tmp_path / "kit"
    shutil.copytree(kit_dir, work)
    assert cli.main(["simulate", "--kit", str(work)]) == 0
    assert cli.main(["simulate", "--kit", str(work)]) == 2  # never overwrites returned files
    assert cli.main(["analyze", "--kit", str(work), "--comments"]) == 0
    assert "CURRENT DEFAULTS IS BETTER" in capsys.readouterr().out
    assert (work / "report.md").exists() and (work / "result.json").exists() and (work / "comments.txt").exists()
    assert cli.main(["analyze", "--kit", str(tmp_path / "missing")]) == 2

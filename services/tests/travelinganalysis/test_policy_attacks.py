"""Ways a dishonest program could push raw data through the allowed table."""
from __future__ import annotations

import pytest

from agora.modules.travelinganalysis import policy

COLS = [{"name": "site", "type": "category"}, {"name": "n", "type": "count"}, {"name": "cases", "type": "count"},
        {"name": "mean", "type": "float"}, {"name": "k", "type": "int"}, {"name": "flag", "type": "bool"}]


def man(cols=COLS, **kw):
    m, problems = policy.validate_manifest({"language": "python", "entrypoint": "s.py", "output_schema": {"columns": cols}, **kw})
    assert problems == []
    return m


def go(rows, m=None, min_count=10):
    m = m or man()
    return policy.enforce(m, min_count, {"columns": [c["name"] for c in m["output_schema"]["columns"]], "rows": rows})


def test_nothing_measured_survives_a_small_row():
    _c, rows, sup, v = go([["a", 100, 3, 1.5, 7, True], ["b", 100, 50, 1.5, 7, True]])
    assert v == [] and rows[0] == ["a", None, None, None, None, None] and rows[1][1] == 100 and sup == 5


def test_leaving_out_the_count_does_not_help():
    assert go([["a", None, 50, 1.5, 7, True]])[1] == [["a", None, None, None, None, None]]


def test_empty_group_keeps_its_zero_but_no_other_numbers():
    assert go([["a", 0, 0, 1.5, 7, True]])[1] == [["a", 0, 0, None, None, None]]


def test_a_total_row_does_not_give_the_hidden_row_back():
    m = man([{"name": "site", "type": "category"}, {"name": "n", "type": "count"}])
    assert go([["north", 40], ["south", 3], ["all", 43]], m)[1] == [["north", 40], ["south", None], ["all", None]]
    assert go([["north", 40], ["south", 30], ["all", 70]], m)[1] == [["north", 40], ["south", 30], ["all", 70]]


def test_floats_are_rounded_so_digits_cannot_carry_data():
    assert go([["a", 50, 50, 0.1234567890123, 7, True]])[1][0][3] == 0.123457


@pytest.mark.parametrize("cell,at", [
    (float("nan"), 3), (float("inf"), 3), (10**400, 3), (2**60, 4), (2**60, 1), (-1, 1), (True, 1), ("x\ny", 0), ("x\u200by", 0),
    ("\u202ex", 0), ("a" * 65, 0), (1, 5), ([1], 0), ({"a": 1}, 3)])
def test_odd_values_block_the_whole_table(cell, at):
    row = ["a", 50, 50, 0.5, 7, True]
    row[at] = cell
    _c, rows, _s, v = go([row])
    assert rows is None and v and str(cell) not in v[0]


def test_only_the_agreed_labels():
    m = man([{"name": "site", "type": "category", "values": ["north", "south"]}, {"name": "n", "type": "count"}])
    assert go([["north", 50]], m)[3] == [] and go([["patient 17", 50]], m)[1] is None


@pytest.mark.parametrize("cols", [
    [{"name": "mean", "type": "float"}], [{"name": "k", "type": "int"}], [{"name": "f", "type": "bool"}], ["x"], "x",
    [{"name": "a\n", "type": "count"}], [{"name": "a", "type": "category", "values": ["x\u200b"]}],
    [{"name": "a", "type": "count", "values": ["x"]}], [{"name": "a", "type": "count"}] * 2])
def test_bad_shapes_refused(cols):
    assert policy.validate_manifest({"language": "python", "entrypoint": "s.py", "output_schema": {"columns": cols}})[1]


def test_entrypoint_must_be_a_plain_relative_path():
    for e in ("../x.py", "/x.py", "a b.py", "", "x\n"):
        assert policy.validate_manifest({"language": "python", "entrypoint": e, "output_schema": {
            "columns": [{"name": "n", "type": "count"}]}})[1], e

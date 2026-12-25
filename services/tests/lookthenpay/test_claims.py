"""The claims: what each kind means, what a listing may ask for, and files made to break the checker."""
import json
import time
from pathlib import Path

import pytest
from fastapi import HTTPException

from agora.modules.lookthenpay import check_job, claims

GOOD = b"id,age,dx\n1,20,a\n2,30.5,b\n3,-4,a\n"


def check(data: bytes, kind: str, **params) -> bool:
    a = claims.normalize([{"id": "x", "kind": kind, "params": params}])
    return check_job.evaluate(a, check_job.measure(data, a))["x"]


@pytest.mark.parametrize(("kind", "params", "data", "want"), [
    ("row_count_at_least", {"min": 3}, GOOD, True), ("row_count_at_least", {"min": 4}, GOOD, False),
    ("row_count_at_most", {"max": 3}, GOOD, True), ("row_count_at_most", {"max": 2}, GOOD, False),
    ("columns_include", {"columns": ["dx", "id"]}, GOOD, True), ("columns_include", {"columns": ["sex"]}, GOOD, False),
    ("rows_complete", {}, GOOD, True), ("rows_complete", {}, GOOD + b"4,5\n", False),
    ("no_missing_values", {}, GOOD, True), ("no_missing_values", {}, GOOD + b"4,NA,b\n", False),
    ("no_missing_values", {"columns": ["dx"]}, GOOD + b"4,,b\n", True),
    ("no_missing_values", {"columns": ["gone"]}, GOOD, False),
    ("column_range", {"column": "age", "min": -4, "max": 30.5}, GOOD, True),
    ("column_range", {"column": "age", "min": 0}, GOOD, False),
    ("column_range", {"column": "dx", "min": 0}, GOOD, False),
    ("column_type", {"column": "id", "type": "integer"}, GOOD, True),
    ("column_type", {"column": "age", "type": "integer"}, GOOD, False),
    ("column_type", {"column": "age", "type": "number"}, GOOD, True),
    ("column_type", {"column": "d", "type": "date"}, b"d\n2026-02-28\n", True),
    ("column_type", {"column": "d", "type": "date"}, b"d\n28/02/2026\n", False),
    ("allowed_values", {"column": "dx", "values": ["a", "b"]}, GOOD, True),
    ("allowed_values", {"column": "dx", "values": ["a"]}, GOOD, False),
    ("unique_values", {"column": "id"}, GOOD, True), ("unique_values", {"column": "dx"}, GOOD, False),
    ("no_formulas", {}, GOOD, True), ("no_formulas", {}, GOOD + b"4,1,=HYPERLINK(1)\n", False),
    ("format_is", {"format": "csv"}, GOOD, True), ("format_is", {"format": "json"}, GOOD, False),
    ("format_is", {"format": "tsv"}, b"a\tb\n1\t2\n", True), ("format_is", {"format": "zip"}, b"PK\x03\x04rest", True),
    ("format_is", {"format": "jsonl"}, b'{"a":1}\n{"a":2}\n', True),
    ("format_is", {"format": "json"}, b'[{"a":1}]', True),
    ("metric_at_least", {"metric": "auc", "min": 0.8}, b'{"metrics":{"auc":0.9}}', True),
    ("metric_at_most", {"metric": "err", "max": 0.1}, b'{"metrics":{"err":0.2}}', False),
])
def test_each_kind(kind, params, data, want):
    assert check(data, kind, **params) is want


def test_every_catalogue_kind_reads_as_a_sentence_and_is_answered():
    params = {"min": 1, "max": 2, "columns": ["a"], "column": "a", "type": "number", "values": ["1"], "format": "csv",
              "sha256": "a" * 64, "metric": "auc"}
    for c in claims.CLAIMS:
        a = {"id": "x", "kind": c["kind"], "params": {p.rstrip("?"): params[p.rstrip("?")] for p in c["params"]}}
        n = claims.normalize([a])[0]
        assert claims.describe(n) and "_" not in claims.describe(n)
        assert check_job.evaluate([n], check_job.measure(b"")) == {"x": False}  # an empty file proves nothing


@pytest.mark.parametrize("bad", [
    [], [{"kind": "vibes"}], [{"kind": "row_count_at_least"}], [{"kind": "row_count_at_least", "params": {"min": -1}}],
    [{"kind": "row_count_at_least", "params": {"min": "10"}}], [{"kind": "row_count_at_least", "params": {"min": True}}],
    [{"kind": "rows_complete", "params": {"extra": 1}}], [{"kind": "rows_complete", "params": [1]}],
    [{"kind": "column_range", "params": {"column": "a"}}],
    [{"kind": "column_range", "params": {"column": "a", "min": 5, "max": 1}}],
    [{"kind": "column_range", "params": {"column": "a", "min": float("nan")}}],
    [{"kind": "format_is", "params": {"format": "exe"}}], [{"kind": "columns_include", "params": {"columns": ["x"] * 51}}],
    [{"kind": "columns_include", "params": {"columns": ["x" * 201]}}],
    [{"id": "a b", "kind": "rows_complete"}], [{"id": "a", "kind": "rows_complete"}, {"id": "a", "kind": "rows_complete"}],
    [{"kind": "rows_complete"}] * 21,
    [{"kind": "columns_include", "params": {"columns": [f"{i}-{j}" + "x" * 190 for j in range(50)]}} for i in range(3)],
])
def test_bad_claims_are_refused(bad):
    with pytest.raises(HTTPException) as e:
        claims.normalize(bad)
    assert e.value.status_code == 400


WATCH = claims.normalize([{"id": "u", "kind": "unique_values", "params": {"column": "a"}},
                          {"id": "n", "kind": "no_missing_values"}, {"id": "r", "kind": "row_count_at_least", "params": {"min": 1}},
                          {"id": "m", "kind": "metric_at_least", "params": {"metric": "auc", "min": 0}}])


@pytest.mark.parametrize("data", [
    b"\x00" * 5000, b"\xff\xfe\x00a", b"a,b\n\xff\xff\n", b"[" * 200_000, b'{"a":' * 100_000, b'{"metrics":{"auc":NaN}}',
    b'{"metrics":{"auc":' + b"9" * 6000 + b"}}", b'{"metrics":{"auc":true}}', b'{"metrics":{"auc":"1"}}',
    b'a\n"' + b"x" * 2_000_000 + b'"\n', b'a\n"unclosed', b"," * 20_000 + b"\n1", b"PK\x03\x04" + b"\x00" * 1000,
    b"\x1f\x8b" + b"\x00" * 1000, b"", b"\n\n\n",
], ids=lambda d: repr(d[:12]))
def test_hostile_files_fail_every_claim_quickly(data):
    t = time.perf_counter()
    out = check_job.evaluate(WATCH, check_job.measure(data, WATCH))
    assert not any(out.values()), out
    assert time.perf_counter() - t < 5


def test_cells_cannot_smuggle_numbers():
    for v in (b"1e999", b"inf", b"0x10", b"1_000", b"9" * 500):
        assert not check(b"a\n" + v + b"\n", "column_type", column="a", type="number"), v


def test_the_script_writes_only_pass_or_fail(tmp_path):
    f, out = tmp_path / "f", tmp_path / "out"
    f.write_bytes(GOOD)
    out.mkdir()
    a = claims.normalize([{"id": "x", "kind": "unique_values", "params": {"column": "dx"}}, {"id": "y", "kind": "rows_complete"}])
    assert check_job.main([json.dumps(a), str(f), str(out)]) == 0
    assert [p.name for p in out.iterdir()] == ["results.json"]
    assert json.loads((out / "results.json").read_text()) == {"x": False, "y": True}


def test_script_fits_on_a_command_line():
    from agora.modules.lookthenpay.sealed import JOB_SOURCE

    assert len(JOB_SOURCE) + claims.MAX_SPEC_BYTES < 100_000  # one argument may be 128 KiB on Linux


def test_large_numbers_are_written_out():
    a = {"id": "r", "kind": "column_range", "params": {"column": "pop", "min": 1234567, "max": 98765432.5}}
    assert claims.describe(a) == "Every value in \u201cpop\u201d is between 1,234,567 and 98765432.5"


def test_the_shared_cases_hold():
    """The web app tests a seller's file before listing it; its vitest reads the same cases (fileCheck.test.ts)."""
    cases = json.loads((Path(__file__).parent / "claim_cases.json").read_text(encoding="utf-8"))
    for a in cases["claims"]:
        assert claims.describe(a) == a["text"]
    for f in cases["files"]:
        facts = check_job.measure(f["content"].encode(), cases["claims"])
        assert check_job.evaluate(cases["claims"], facts) == f["kept"], f["name"]

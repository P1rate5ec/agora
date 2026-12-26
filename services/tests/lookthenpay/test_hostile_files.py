"""Files and folders made to break the checker or to win a claim they do not keep: every one fails, quickly, within the
memory of the sealed room, and says nothing but pass or fail."""
from __future__ import annotations

import gzip
import io
import json
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from agora.modules.lookthenpay import check_job, claims, held
from agora.modules.lookthenpay.sealed import JOB_SOURCE
from tests.conftest import auth
from tests.lookthenpay.helpers import L, bought
from tests.lookthenpay.test_claims import check

ROWS = {"id": "rows", "kind": "row_count_at_least", "params": {"min": 1}}
FULL = {"id": "full", "kind": "no_missing_values", "params": {}}
MB = 1024 * 1024


def run_job(tmp_path: Path, asked: list[dict]) -> dict:
    """Exactly as in the room: a separate `python -I -c`, with its own limits. `artifact` must be in tmp_path."""
    out = tmp_path / "out"
    out.mkdir()
    r = subprocess.run([sys.executable, "-I", "-c", JOB_SOURCE, json.dumps(asked), str(tmp_path / "artifact"), str(out)],
                       capture_output=True, text=True, check=False, timeout=120)
    assert r.returncode == 0 and r.stdout == "" and r.stderr == "", r.stderr[-500:]
    assert [p.name for p in out.iterdir()] == ["results.json"]
    got = json.loads((out / "results.json").read_text())
    assert set(got) == {a["id"] for a in asked} and all(type(v) is bool for v in got.values())
    return got


def _repeat(piece: bytes, size: int):
    def write(f):
        block = piece * (MB // len(piece))
        for _ in range(size // len(block)):
            f.write(block)
    return write


@pytest.mark.parametrize("write", [
    _repeat(b"x", 190 * MB), _repeat(b",", 190 * MB), _repeat("é".encode(), 190 * MB),
    lambda f: (f.write(b"a,b\n"), _repeat(b"1,", 190 * MB)(f)),
    lambda f: (f.write(b"a,b\n"), _repeat(b'"\n",', 100 * MB)(f)),  # one row over millions of lines
    lambda f: (f.write(b"["), _repeat(b"{},", 31 * MB)(f), f.write(b"{}]")),
    lambda f: (f.write(b"["), _repeat(b"[],", 31 * MB)(f), f.write(b"[]]")),
], ids=["one line", "columns", "wide letters", "wide row", "quoted row", "json objects", "json lists"])
def test_huge_rows_fail_inside_the_memory_of_the_room(tmp_path, write):
    with open(tmp_path / "artifact", "wb") as f:
        write(f)
    asked = [FULL, {"id": "same", "kind": "sha256_equals", "params": {"sha256": "0" * 64}}]
    assert run_job(tmp_path, asked) == {"full": False, "same": False}


def _bomb() -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("../../../etc/passwd", b"\x00" * (50 * MB))
    return out.getvalue()


@pytest.mark.parametrize("data", [
    _bomb(), gzip.compress(b"id\n1\n" * MB), "id,a\n1,2\n".encode("utf-16"), "id,a\n1,2\n".encode("utf-16-le"),
    "id,a\n1,2\n".encode("utf-32"), b"id\x00,a\n1,2\n", b"id,a\n1,2\n3,\x00\n", b"id,a\n1,\"2\n", b"id,a\n1,\"2\"x\n",
    b"\xff\xfeid\n1\n", b"id\n\xc3\x28\n", b"[" * 200_000, b'{"a":' * 100_000, b'[{"a":NaN}]', b'[{"a":1e999999}',
    b'{"rows":[{"a":1,"a":""}]}', b'{"a":1,"a":2}\n{"a":3,"a":4}\n', b"\r" * 1000, b"\n\n\n", b"\xef\xbb\xbf",
])
def test_what_cannot_be_read_never_keeps_a_claim(data):
    a = claims.normalize([ROWS, FULL, {"id": "u", "kind": "unique_values", "params": {"column": "a"}}])
    assert check_job.evaluate(a, check_job.measure(data, a)) == {"rows": False, "full": False, "u": False}


def test_utf8_bom_and_quoted_newlines_are_still_read():
    assert check(b'\xef\xbb\xbfid,a\n1,"x\ny"\n2,"z"\n', "row_count_at_most", max=2)
    assert check(b'\xef\xbb\xbfid,a\n1,"x\ny"\n', "columns_include", columns=["id"])


@pytest.mark.parametrize("data", [b"age,age\n20,old\n", b"age, age\n20,old\n", b"id,age,age\n1,20,\n"])
def test_a_second_column_of_the_same_name_does_not_hide_behind_the_first(data):
    assert not check(data, "column_type", column="age", type="number")
    assert not check(data, "column_range", column="age", min=0)
    assert not check(data, "no_missing_values", columns=["age"])


def test_a_formula_in_the_first_line_counts():
    assert not check(b'id,"=HYPERLINK(1)"\n1,2\n', "no_formulas")
    assert not check(b'[{"=1+1":3}]', "no_formulas")


def test_a_type_known_by_its_first_bytes_says_so():
    text = claims.describe({"kind": "format_is", "params": {"format": "zip"}})
    assert "first bytes" in text and "first bytes" not in claims.describe({"kind": "format_is", "params": {"format": "csv"}})


# ---- the folder on the host ------------------------------------------------------------------------------------------
@pytest.fixture
def shared_tmp(monkeypatch, tmp_path):
    monkeypatch.delenv("AGORA_LTP_HELD_DIR")
    monkeypatch.setattr(held.tempfile, "gettempdir", lambda: str(tmp_path))
    return tmp_path


def test_a_link_waiting_at_the_known_place_is_refused(shared_tmp):
    theirs = shared_tmp / "theirs"
    theirs.mkdir()
    (shared_tmp / "agora-ltp").symlink_to(theirs)
    with pytest.raises(held.HeldError):
        held.open_dir()
    assert list(theirs.iterdir()) == []


def test_the_folder_is_ours_alone_and_no_link_inside_is_followed(shared_tmp):
    (shared_tmp / "agora-ltp").mkdir(mode=0o777)
    (shared_tmp / "agora-ltp").chmod(0o777)
    sid = held.open_dir()
    root = shared_tmp / "agora-ltp"
    assert root.stat().st_mode & 0o077 == 0 and (root / sid).stat().st_mode & 0o077 == 0
    target = shared_tmp / "target"
    target.write_text("keep")
    (root / sid / "part").symlink_to(target)
    with pytest.raises(OSError):
        held.append(sid, 0, b"x")
    assert target.read_text() == "keep"
    assert held.wipe(sid) and target.read_text() == "keep"


@pytest.mark.parametrize("sid", ["..", "../x", "ltpg_" + "a" * 31, "ltpg_" + "A" * 32, "ltpg_" + "a" * 32 + "/..", "", None])
def test_no_other_folder_can_be_named(sid):
    assert held.package_path(sid) is None and held.received(sid) == 0
    with pytest.raises(held.HeldError):
        held.append(sid or "", 0, b"x")


def test_the_opened_file_is_never_on_disk_and_the_key_is_not_cached(client, db, make_user, tmp_path):
    seller, buyer = make_user(), make_user()
    pid = bought(client, db, seller, buyer)
    assert client.post(f"{L}/purchases/{pid}/check", headers=auth(buyer)).json()["state"] == "exchanged"
    assert b"id,age,dx,seen" not in b"".join(p.read_bytes() for p in tmp_path.rglob("*") if p.is_file())
    assert client.get(f"{L}/purchases/{pid}/key", headers=auth(buyer)).headers["cache-control"] == "no-store"

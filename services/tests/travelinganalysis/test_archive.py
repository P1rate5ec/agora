"""Hostile archives are refused at upload, before anybody is asked to look at them."""
from __future__ import annotations

import gzip
import io
import tarfile

import pytest

from agora.modules.travelinganalysis import archive
from agora.modules.travelinganalysis.archive import ArchiveError, inspect, read_file

from .test_container_runner import tgz


def raw(*members: tuple[tarfile.TarInfo, bytes], fmt: int = tarfile.PAX_FORMAT) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz", format=fmt) as tf:
        for info, body in members:
            tf.addfile(info, io.BytesIO(body))
    return buf.getvalue()


def member(name: str, body: bytes = b"x", kind: bytes = tarfile.REGTYPE, link: str = "") -> tuple[tarfile.TarInfo, bytes]:
    i = tarfile.TarInfo(name)
    i.type, i.linkname, i.size = kind, link, len(body) if kind == tarfile.REGTYPE else 0
    return i, body


OK = member("score.py", b"print(1)")


def test_listing_and_reading():
    data = raw(member("./pkg", kind=tarfile.DIRTYPE), member("./pkg/score.py", b"print('h\xc3\xa9')\n"), member("w.bin", b"\0\1"))
    files = inspect(data, "pkg/score.py")
    assert [(f["path"], f["text"]) for f in files] == [("pkg/score.py", True), ("w.bin", False)]
    assert read_file(data, "pkg/score.py")["text"] == "print('hé')\n" and read_file(data, "w.bin")["text"] is None
    with pytest.raises(ArchiveError):
        read_file(data, "nope.py")


@pytest.mark.parametrize("bad", [
    member("../x.py"), member("/etc/x"), member("a/../../x"), member("a\\..\\x"), member("x y.py"), member("x\u202ey.py"),
    member("l", kind=tarfile.SYMTYPE, link="/etc/passwd"), member("l", kind=tarfile.LNKTYPE, link="score.py"),
    member("f", kind=tarfile.FIFOTYPE), member("d", kind=tarfile.CHRTYPE), member("d", kind=tarfile.BLKTYPE),
    member("score.py", b"other"), member("./score.py", b"other"), member("SCORE.py", b"other"), member("score.py/x")])
def test_unsafe_members_refused(bad):
    with pytest.raises(ArchiveError):
        inspect(raw(OK, bad), "score.py")


def test_bombs_and_broken_files_refused(monkeypatch):
    with pytest.raises(ArchiveError, match="too much"):
        inspect(gzip.compress(b"\0" * (archive.MAX_UNPACKED + 1)), "score.py")
    with pytest.raises(ArchiveError, match="at most"):
        inspect(raw(OK, *[member(f"f{i}") for i in range(archive.MAX_FILES + 1)]), "score.py")
    good = raw(OK)
    for data in (b"", b"not an archive", good[:-20], good + good, good + b"trailing", gzip.compress(b"plain text")):
        with pytest.raises(ArchiveError):
            inspect(data, "score.py")
    with pytest.raises(ArchiveError, match="no file named"):
        inspect(good, "main.py")


def test_huge_pax_header_is_capped_with_everything_else():
    i, body = member("score.py", b"1")
    i.pax_headers = {"comment": "a" * (archive.MAX_UNPACKED + 10)}
    with pytest.raises(ArchiveError):
        inspect(raw((i, body)), "score.py")


def test_hidden_characters_are_pointed_out():
    for bad in ("x = 1 \u202e# safe", "a\u200bb", "a\x1b[2K"):
        assert read_file(tgz({"score.py": bad.encode()}), "score.py")["hidden_characters"], repr(bad)
    assert not read_file(tgz({"score.py": "\ufeffdef f():\r\n\treturn 'é'\n".encode()}), "score.py")["hidden_characters"]

"""Found while walking Traveling Analysis against Postgres and real containers."""
from __future__ import annotations

import asyncio
import io
import subprocess
import sys
import tarfile

import pytest

from agora.core.db import session_factory
from agora.core.groups import create_group
from agora.modules.travelinganalysis import common, datasets, runner, service
from agora.modules.travelinganalysis.models import AnalysisDataset
from tests.conftest import _PG_URL, auth

from .test_lifecycle import T, make_dataset, send
from .test_travelinganalysis import MANIFEST, world  # noqa: F401 - fixture

postgres_only = pytest.mark.skipif(not _PG_URL, reason="needs AGORA_TEST_DATABASE_URL (real row locks)")


def test_own_data_is_never_crowded_out_of_the_list(client, db, world, make_user, monkeypatch):  # noqa: F811
    did = make_dataset(client, world)
    monkeypatch.setattr(datasets, "LIST_LIMIT", 3)
    stranger = make_user("Stranger")
    loud = create_group(db, "Loud", stranger.id, meta={"visibility": "public"})
    quiet = create_group(db, "Quiet", stranger.id)
    db.add_all([AnalysisDataset(owner_group_id=g.id, title=f"D{i}", listed=True, created_by=stranger.id, files=[])
                for g in (loud, quiet) for i in range(20)])
    db.commit()
    assert did in [d["dataset_id"] for d in client.get(f"{T}/datasets", headers=auth(world["owner"])).json()]
    seen = client.get(f"{T}/datasets", headers=auth(world["req"])).json()
    assert len(seen) == 3 and {d["group_name"] for d in seen} == {"Loud"}  # private groups never use up the places


def test_a_private_groups_name_is_not_told_with_its_listed_data(client, db, world):  # noqa: F811
    make_dataset(client, world)
    url = f"{T}/datasets?group_id={world['g'].id}"
    assert client.get(url, headers=auth(world["req"])).json()[0]["group_name"] is None
    assert client.get(url, headers=auth(world["owner"])).json()[0]["group_name"] == world["g"].name


def test_data_of_an_archived_group_can_still_be_deleted(client, db, world):  # noqa: F811
    did = make_dataset(client, world)
    db.get(type(world["g"]), world["g"].id).status = "archived"
    db.commit()
    assert [d["dataset_id"] for d in client.get(f"{T}/datasets", headers=auth(world["owner"])).json()] == [did]
    assert client.get(f"{T}/datasets", headers=auth(world["req"])).json() == []
    assert client.post(f"{T}/datasets/{did}/files?name=more.csv", content=b"x", headers=auth(world["owner"])).status_code == 409
    assert client.delete(f"{T}/datasets/{did}", headers=auth(world["owner"])).status_code == 200


def test_uploads_do_not_run_on_the_event_loop(client, db, world, monkeypatch):  # noqa: F811
    did = make_dataset(client, world)
    pid = send(client, world, did, upload=False)
    seen = []

    def where(*_a):
        try:
            asyncio.get_running_loop()
            seen.append("loop")
        except RuntimeError:
            seen.append("thread")
        return {}

    monkeypatch.setattr(service, "upload_archive", where)
    monkeypatch.setattr(datasets, "add_file", where)
    monkeypatch.setattr(datasets, "view", lambda *_a: {})
    client.post(f"{T}/packages/{pid}/archive", content=b"x", headers=auth(world["req"]))
    client.post(f"{T}/datasets/{did}/files?name=x.csv", content=b"x", headers=auth(world["owner"]))
    assert seen == ["thread", "thread"]


def test_code_in_several_files_works_without_tricks(tmp_path):
    for d in ("data", "out", "work"):
        (tmp_path / d).mkdir()
    with tarfile.open(tmp_path / "p.tar.gz", "w:gz") as tf:
        main = b"import helper, json\nprint(json.dumps({'columns': ['n'], 'rows': [[helper.N]]}))\n"
        for name, text in (("src/helper.py", b"N = 7\n"), ("src/main.py", main)):
            m = tarfile.TarInfo(name)
            m.size = len(text)
            tf.addfile(m, io.BytesIO(text))
    cmd = runner.ContainerRunner().command({**MANIFEST, "entrypoint": "src/main.py"})
    paths = {"/in/a/package.tar.gz": "p.tar.gz", "/in/b": "data", "/out": "out", "/work": "work"}
    cmd = [sys.executable, *[str(tmp_path / paths[c]) if c in paths else c for c in cmd[1:]]]
    assert subprocess.run(cmd, check=False).returncode == 0
    assert "[[7]]" in (tmp_path / "out" / "result.json").read_text()


@postgres_only
def test_a_request_during_a_long_run_is_answered_not_parked(client, db, world, monkeypatch):  # noqa: F811
    from datetime import timedelta

    from agora.core.ids import utcnow
    from agora.modules.travelinganalysis import api
    from agora.modules.travelinganalysis.models import AnalysisPackage

    did = make_dataset(client, world)
    pid, late = send(client, world, did), send(client, world, did)
    for p in (pid, late):
        db.get(AnalysisPackage, p).expires_at = utcnow() - timedelta(minutes=1)
    db.commit()
    monkeypatch.setattr(common, "WAIT_MS", 300)
    other = session_factory()()
    try:
        common.lock(other, pid)
        r = client.post(f"{T}/packages/{pid}/withdraw", headers=auth(world["req"]))
        assert r.status_code == 409 and "in progress" in r.json()["detail"]
        assert api.expire_due(db) == 1  # the job goes on with the other one
        db.commit()
    finally:
        other.rollback()
        other.close()
    assert client.get(f"{T}/packages/{late}", headers=auth(world["req"])).json()["status"] == "expired"

"""Publishing with the modules it can do without switched off, and integrity checks that keep others' drafts private."""
import pytest

from agora.core import groups, release
from tests.publishing.helpers import Api, reviewed

TEXT = " ".join(f"word{i} measured the thing number {i * 7} twice" for i in range(80))


@pytest.fixture
def without(monkeypatch):
    def off(*mods: str) -> None:
        for x in mods:
            monkeypatch.setenv(f"AGORA_FEATURE_{x.upper()}", "off")
        release.reload()

    yield off
    monkeypatch.undo()
    release.reload()


def test_whole_way_without_seal_ledger_missingpiece_and_registry(client, world, make_user, without):
    without("seal", "ledger", "missingpiece", "ipregistry")
    assert not release.is_running("seal")
    ada = Api(client, world.a1)
    mid = ada.post("/manuscripts", 201, group_id=world.g.id, title="T", abstract="A", content="x", ledger_subject_id="paper-1")["id"]
    assert "manual author list" in ada.post(f"/manuscripts/{mid}/authors/sync", 400)["detail"]
    ada.post(f"/manuscripts/{mid}/authors/sync", manual=[{"user_id": world.a1.id}])
    ada.post(f"/manuscripts/{mid}/ready")
    ada.post(f"/manuscripts/{mid}/authors/confirm")
    ada.post(f"/manuscripts/{mid}/preprint", 201)
    rv = reviewed(ada, Api(client, make_user("Rev")), mid)
    assert rv["seal_id"] is None
    assert ada.get(f"/manuscripts/{mid}")["versions"][0]["seal_id"] is None
    assert [b["kind"] for b in ada.get(f"/manuscripts/{mid}/badges")] == ["peer_reviewed"]
    url = f"/manuscripts/{mid}/badges/open"
    ada.post(url, 400, kind="open_data", url="https://data.example.org/x")
    ada.post(url, 400, kind="open_data", url="javascript:alert(1)", sha256="a" * 64)
    b = ada.post(url, 201, kind="open_data", url="https://data.example.org/x", sha256="A" * 64)
    assert b["evidence"]["registry_checked"] is False and b["evidence"]["sha256"] == "a" * 64


def test_overlap_never_shows_another_groups_draft(client, db, world, make_user):
    out = make_user("Out")
    g2 = groups.create_group(db, "Other lab", out.id, [])
    db.commit()
    Api(client, out).post("/manuscripts", 201, group_id=g2.id, title="Secret discovery", content=TEXT)
    ada = Api(client, world.a1)
    mid = ada.post("/manuscripts", 201, group_id=world.g.id, title="Mine", content=TEXT + " and more")["id"]
    r = ada.get(f"/manuscripts/{mid}/integrity")
    assert r["similarity"]["matches"] == [] and r["similarity"]["compared_with"] == 0 and "Secret" not in str(r)
    # an editor is told that there is an overlap, not with what
    from agora.modules.publishing import integrity, manuscripts
    from agora.modules.publishing.common import get_manuscript

    s = integrity.screen(db, get_manuscript(db, mid), manuscripts.latest_version(db, mid), for_editor=True)
    assert s["similarity"]["status"] == "flagged" and s["similarity"]["matches"][0]["manuscript_id"] is None
    assert "Secret" not in str(s) and out.id not in str(s)


def test_overlap_works_in_any_script():
    from agora.modules.publishing import integrity_refs, integrity_text

    zh = "我们测量了细胞在不同温度下的生长速度并与先前的结果进行了比较" * 3
    assert integrity_text.compare(zh, zh)["contained"] == 1.0
    assert integrity_text.compare(zh, "完全不同的句子关于历史与音乐的研究方法和问题")["contained"] < 0.1
    assert integrity_text.compare("Étude des protéines à haute température en Océanie", "")["contained"] == 0
    r = integrity_refs.check(["王伟 (2020) 细胞生长", "李娜 (2021) 温度与生长", " "], ["Zoë Müller"])
    assert r["duplicates"] == [] and r["count"] == 2


def test_signatures_are_stored_and_fast_enough(client, db, world):
    from time import perf_counter

    from agora.modules.publishing import integrity_text
    from agora.modules.publishing.models import PubVersion

    t = perf_counter()
    integrity_text.signature(" ".join(f"w{i}" for i in range(150_000)))
    assert perf_counter() - t < 10
    ada = Api(client, world.a1)
    mid = ada.post("/manuscripts", 201, group_id=world.g.id, title="A", content=TEXT)["id"]
    ada.get(f"/manuscripts/{mid}/integrity")
    db.expire_all()
    assert db.query(PubVersion).one().signature["n"] > 0


def test_figures_can_be_listed_and_removed(client, world, make_user):
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (64, 64), (10, 200, 30)).save(buf, "PNG")
    ada = Api(client, world.a1)
    mid = ada.post("/manuscripts", 201, group_id=world.g.id, title="A")["id"]
    r = client.post(f"/v1/publishing/manuscripts/{mid}/figures", headers=ada.h, files={"file": ("a.png", buf.getvalue(), "image/png")})
    fid = r.json()["id"]
    assert [f["filename"] for f in ada.get(f"/manuscripts/{mid}/figures")] == ["a.png"]
    Api(client, make_user("Out")).delete(f"/manuscripts/{mid}/figures/{fid}", 404)
    ada.delete(f"/manuscripts/{mid}/figures/{fid}")
    ada.delete(f"/manuscripts/{mid}/figures/{fid}", 404)

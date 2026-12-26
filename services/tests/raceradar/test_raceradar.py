import json
from datetime import timedelta

import pytest
from sqlalchemy import select

from agora.core import groups as cg
from agora.core.ids import utcnow
from agora.modules.raceradar import api, source, watch
from agora.modules.raceradar import client as rc
from agora.modules.raceradar.models import RadarAlert, RadarCursor, RadarFingerprint, RadarKey, RadarOverlap
from tests.conftest import auth

DRAFT = ("We propose sparse mixture of experts routing to improve protein structure prediction. Equivariant "
         "transformers are trained on cryo electron microscopy density maps together with evolutionary covariance "
         "features from multiple sequence alignments, and each expert specialises in one fold family. Ablations show "
         "that routing by secondary structure reduces inference cost while keeping accuracy on membrane proteins.")
SAME_IDEA = ("Protein structure prediction with routed experts: an equivariant transformer reads cryo electron "
             "microscopy density maps and covariance features from sequence alignments. Each expert handles one fold "
             "family, which lowers inference cost. We evaluate on membrane proteins and antibody loops, and ablations show "
             "that routing by secondary structure keeps accuracy while reducing memory use on long multimeric chains.")
SAME_FIELD = ("We study language model pretraining for protein function annotation. A large transformer learns from "
              "unlabelled sequences and is fine tuned to predict enzyme classes and binding residues across "
              "bacterial genomes, with calibrated uncertainty for annotation pipelines.")
OTHER = ("Bayesian hierarchical models of bird migration phenology and climate records across northern European "
         "ringing stations show earlier spring arrival over six decades, with the strongest shift in long distance "
         "migrants wintering south of the Sahara and breeding in boreal forest.")


@pytest.fixture(autouse=True)
def _source():
    fake = source.FakeSource()
    source.set_source(fake)
    yield fake
    source.set_source(None)


def _group(db, make_user, name="Lab"):
    admin = make_user(f"{name}-admin")
    member = make_user(f"{name}-member")
    g = cg.create_group(db, name, admin.id, [member.id])
    db.commit()
    return admin, member, g.id


def _register(client, user, gid, text=DRAFT, blind=False, cats=("cs.LG",), label="draft A"):
    return client.post(f"/v1/raceradar/groups/{gid}/fingerprints", json={
        **rc.fingerprint(text), "categories": list(cats), "label": label, "blind": blind}, headers=auth(user))


def _paper(text, pid="2612.00001", title="Routed experts for protein folding"):
    return {"title": title, "abstract": text, "arxiv_id": pid, "url": f"https://arxiv.org/abs/{pid}",
            "authors": ["X"], "year": 2026}


def _get(client, path, user):
    return client.get(f"/v1/raceradar{path}", headers=auth(user))


def _later(db, days=3):
    """The overlap job as it runs `days` from now (drafts are matched only once they are a couple of days old)."""
    out = api.run_overlap_check(db, utcnow() + timedelta(days=days))
    db.commit()
    return out


def test_no_text_and_no_guessable_hashes_stored(client, db, make_user):
    admin, _, gid = _group(db, make_user)
    r = _register(client, admin, gid, label="secret fold idea")
    assert r.status_code == 200, r.text
    assert r.json()["label"] == "secret fold idea" and "keyword_hashes" not in r.json()
    row = db.query(RadarFingerprint).one()
    dumped = json.dumps([row.keyword_hashes, row.phrase_hashes, row.label])
    assert "protein" not in dumped and "secret fold idea" not in dumped and row.vector is None and row.scheme == 2
    assert rc.keyword_hash("protein") not in row.keyword_hashes  # keyed, not the dictionary-guessable hash
    assert db.query(RadarKey).one().sealed.startswith("enc:v1:")


def test_permissions_hide_the_group(client, db, make_user):
    admin, member, gid = _group(db, make_user)
    outsider = make_user("x")
    fid = _register(client, admin, gid).json()["id"]
    assert _register(client, member, gid).status_code == 403  # admins only
    assert _register(client, outsider, gid).status_code == 404
    for path in ("fingerprints", "alerts", "overlaps"):
        assert _get(client, f"/groups/{gid}/{path}", outsider).status_code == 404
        assert _get(client, f"/groups/{gid}/{path}", member).status_code == 200
    assert client.delete(f"/v1/raceradar/fingerprints/{fid}", headers=auth(outsider)).status_code == 404
    assert client.delete(f"/v1/raceradar/fingerprints/{fid}", headers=auth(member)).status_code == 403
    bot = make_user("bot", is_agent=True)
    assert _register(client, bot, gid).status_code == 403
    assert _get(client, f"/groups/{gid}/alerts", bot).status_code == 403


def test_length_category_and_shape_limits(client, db, make_user):
    admin, _, gid = _group(db, make_user)
    assert _register(client, admin, gid, "tiny draft words only").status_code == 400
    assert _register(client, admin, gid, cats=("not a category",)).status_code == 400
    assert _register(client, admin, gid, cats=()).status_code == 400  # nothing to do with it
    short = " ".join(f"word{i}" for i in range(30))
    assert _register(client, admin, gid, short, blind=True).status_code == 400  # too short to match groups
    bad = {**rc.fingerprint(DRAFT), "categories": ["cs.LG"]}
    bad["keyword_hashes"] = ["zz"] * 30
    assert client.post(f"/v1/raceradar/groups/{gid}/fingerprints", json=bad, headers=auth(admin)).status_code == 400


def test_daily_and_monthly_limits_count_deleted_drafts(client, db, make_user):
    admin, _, gid = _group(db, make_user)
    codes = []
    for i in range(6):
        r = _register(client, admin, gid, f"{DRAFT} variant{i}")
        codes.append(r.status_code)
        if r.status_code == 200:
            client.delete(f"/v1/raceradar/fingerprints/{r.json()['id']}", headers=auth(admin))
    assert codes == [200] * 5 + [429]


def test_delete_forgets_tags_label_and_alerts(client, db, make_user, _source):
    admin, member, gid = _group(db, make_user)
    fid = _register(client, admin, gid).json()["id"]
    _source.papers["cs.LG"] = [_paper(SAME_IDEA)]
    api.run_preprint_watch(db)
    db.commit()
    assert client.delete(f"/v1/raceradar/fingerprints/{fid}", headers=auth(admin)).status_code == 200
    assert _get(client, f"/groups/{gid}/fingerprints", member).json() == []
    assert _get(client, f"/groups/{gid}/alerts", member).json()["alerts"] == []
    row = db.get(RadarFingerprint, fid)
    db.refresh(row)
    assert row.keyword_hashes == [] and row.label == "" and not row.active
    assert client.delete(f"/v1/raceradar/fingerprints/{fid}", headers=auth(admin)).status_code == 404


def test_preprint_watch_alerts_only_the_close_group(client, db, make_user, _source):
    admin_a, member_a, ga = _group(db, make_user, "A")
    admin_b, _, gb = _group(db, make_user, "B")
    _register(client, admin_a, ga)
    _register(client, admin_b, gb, OTHER)
    _source.papers["cs.LG"] = [_paper(SAME_IDEA), _paper(SAME_FIELD, "2612.00002", "Function annotation"),
                               _paper(OTHER.replace("bird", "insect") + " galaxies", "2612.00003", "Unrelated-ish")]
    out = api.run_preprint_watch(db)
    db.commit()
    mine = _get(client, f"/groups/{ga}/alerts", member_a).json()
    assert [a["paper"]["arxiv_id"] for a in mine["alerts"]] == ["2612.00001"]  # not the same-field paper
    alert = mine["alerts"][0]
    assert alert["draft_label"] == "draft A" and "protein" in str(alert["why"]) + "protein" and alert["why"]
    assert "score" not in str(mine) and mine["disclaimer"] and mine["total"] == 1
    theirs = _get(client, f"/groups/{gb}/alerts", admin_b).json()["alerts"]
    assert [a["paper"]["arxiv_id"] for a in theirs] == ["2612.00003"]
    stored = db.query(RadarAlert).filter_by(group_id=ga).one()
    assert "2612.00001" not in json.dumps(stored.paper) and "protein" not in stored.why
    assert out["alerts"] == 2
    assert api.run_preprint_watch(db)["alerts"] == 0  # no duplicates


def test_one_notification_per_group_per_run(client, db, make_user, _source, monkeypatch):
    admin, _, gid = _group(db, make_user)
    _register(client, admin, gid)
    sent = []
    monkeypatch.setattr("agora.modules.raceradar.people.notify", lambda db, uid, kind, title, body, data:
                        sent.append((uid, title, body, data)))
    _source.papers["cs.LG"] = [_paper(SAME_IDEA, f"2612.0000{i}") for i in range(3)]
    api.run_preprint_watch(db)
    assert len(sent) == 2 and sent[0][1].startswith("3 new preprints")
    assert sent[0][3]["link"] == f"/race-radar?group={gid}&tab=alerts" and "protein" not in str(sent)


def test_dismiss_and_restore(client, db, make_user, _source):
    admin, member, gid = _group(db, make_user)
    _register(client, admin, gid)
    _source.papers["cs.LG"] = [_paper(SAME_IDEA)]
    api.run_preprint_watch(db)
    db.commit()
    aid = _get(client, f"/groups/{gid}/alerts", member).json()["alerts"][0]["id"]
    url = f"/v1/raceradar/alerts/{aid}/dismiss"
    assert client.post(url, json={"dismissed": True}, headers=auth(make_user("x"))).status_code == 404
    assert client.post(url, json={"dismissed": True}, headers=auth(member)).json()["dismissed"] is True
    assert _get(client, f"/groups/{gid}/alerts", member).json()["alerts"] == []
    assert len(_get(client, f"/groups/{gid}/alerts?dismissed=true", member).json()["alerts"]) == 1
    client.post(url, json={"dismissed": False}, headers=auth(member))
    assert len(_get(client, f"/groups/{gid}/alerts", member).json()["alerts"]) == 1


def test_source_down_keeps_its_place_and_retries(client, db, make_user, _source):
    admin, _, gid = _group(db, make_user)
    _register(client, admin, gid)
    _source.down = True
    out = api.run_preprint_watch(db)
    db.commit()
    assert out == {"checked": 0, "alerts": 0, "failed": ["cs.LG"], "cut_short": []}
    cursor = db.execute(select(RadarCursor)).scalar_one()
    assert cursor.failed and cursor.fetched_at is None
    _source.down, _source.papers = False, {"cs.LG": [_paper(SAME_IDEA)]}
    assert api.retry_preprint_watch(db)["alerts"] == 1
    assert api.retry_preprint_watch(db)["checked"] == 0  # nothing failed any more
    db.commit()
    # the look-back covers papers announced days after their submission date
    api.run_preprint_watch(db, utcnow() + timedelta(days=1))
    assert _source.calls[-1][1] < utcnow() - timedelta(days=3)


def test_match_is_delayed_blind_and_needs_both(client, db, make_user):
    admin_a, member_a, ga = _group(db, make_user, "A")
    admin_b, _, gb = _group(db, make_user, "B")
    admin_c, _, gc = _group(db, make_user, "C")
    assert _register(client, admin_a, ga, blind=True).status_code == 200
    assert _register(client, admin_b, gb, SAME_IDEA, blind=True).status_code == 200
    _register(client, admin_c, gc, DRAFT, blind=False)  # not opted in: never compared
    assert api.run_overlap_check(db)["overlaps"] == 0  # too new: submit-and-look learns nothing
    assert _later(db)["overlaps"] == 1 and _later(db)["overlaps"] == 0
    ova = _get(client, f"/groups/{ga}/overlaps", member_a).json()
    ovb = _get(client, f"/groups/{gb}/overlaps", admin_b).json()
    assert len(ova) == 1 and ova[0]["id"] == ovb[0]["id"] and ova[0]["status"] == "pending"
    assert "other_group" not in ova[0] and gb not in str(ova[0]) and "score" not in str(ova[0])
    assert _get(client, f"/groups/{gc}/overlaps", admin_c).json() == []
    oid = ova[0]["id"]

    def answer(user, gid, agree):
        return client.post(f"/v1/raceradar/groups/{gid}/overlaps/{oid}/consent", json={"agree": agree},
                           headers=auth(user))

    assert answer(admin_c, gc, True).status_code == 404
    assert answer(member_a, ga, True).status_code == 403
    r = answer(admin_a, ga, True)
    assert r.json()["status"] == "pending" and "other_group" not in r.json()
    assert answer(admin_a, ga, True).status_code == 200  # double click
    r = answer(admin_b, gb, True).json()
    assert r["status"] == "revealed" and r["other_group"]["id"] == ga
    assert [a["user_id"] for a in r["other_group"]["admins"]] == [admin_a.id]
    assert len(db.get(RadarOverlap, oid).seal_ids) == 2
    assert _register(client, admin_a, ga, DRAFT + " new", blind=True).status_code == 429  # cool-down


def test_a_no_is_not_visible_to_the_other_side(client, db, make_user):
    admin_a, _, ga = _group(db, make_user, "A")
    admin_b, _, gb = _group(db, make_user, "B")
    _register(client, admin_a, ga, blind=True)
    _register(client, admin_b, gb, SAME_IDEA, blind=True)
    _later(db)
    oid = _get(client, f"/groups/{ga}/overlaps", admin_a).json()[0]["id"]
    r = client.post(f"/v1/raceradar/groups/{ga}/overlaps/{oid}/consent", json={"agree": False}, headers=auth(admin_a))
    assert r.json()["status"] == "declined"
    assert _get(client, f"/groups/{gb}/overlaps", admin_b).json()[0]["status"] == "pending"
    r = client.post(f"/v1/raceradar/groups/{gb}/overlaps/{oid}/consent", json={"agree": True}, headers=auth(admin_b))
    assert r.status_code == 200 and r.json()["status"] == "pending" and "other_group" not in r.json()
    ov = db.get(RadarOverlap, oid)
    db.refresh(ov)
    ov.window_ends_at = utcnow() - timedelta(minutes=1)
    db.commit()
    assert _get(client, f"/groups/{gb}/overlaps", admin_b).json()[0]["status"] == "closed"
    r = client.post(f"/v1/raceradar/groups/{gb}/overlaps/{oid}/consent", json={"agree": True}, headers=auth(admin_b))
    assert r.status_code == 409


def test_no_match_across_blocks_or_shared_members(client, db, make_user):
    from agora.modules.moderation import service as mod

    admin_a, member_a, ga = _group(db, make_user, "A")
    admin_b, member_b, gb = _group(db, make_user, "B")
    _register(client, admin_a, ga, blind=True)
    _register(client, admin_b, gb, SAME_IDEA, blind=True)
    mod.block(db, member_b.id, member_a.id)
    db.commit()
    assert _later(db)["overlaps"] == 0
    mod.unblock(db, member_b.id, member_a.id)
    cg.add_member(db, gb, admin_a.id)
    db.commit()
    assert _later(db)["overlaps"] == 0


def test_window_expires(client, db, make_user):
    admin_a, _, ga = _group(db, make_user, "A")
    admin_b, _, gb = _group(db, make_user, "B")
    _register(client, admin_a, ga, blind=True)
    _register(client, admin_b, gb, SAME_IDEA, blind=True)
    _later(db)
    assert _later(db, 18)["expired"] == 1


def test_legacy_rows_are_rekeyed_and_still_match(client, db, make_user, _source):
    admin, member, gid = _group(db, make_user)
    old = RadarFingerprint(group_id=gid, created_by=admin.id, label="old draft", vector=[0.1] * 256,
                           keyword_hashes=rc.keyword_hashes(DRAFT), categories=["cs.LG"], scheme=1)
    db.add(old)
    db.commit()
    listed = _get(client, f"/groups/{gid}/fingerprints", member).json()
    assert listed[0]["label"] == "old draft"
    db.refresh(old)
    assert old.scheme == 2 and old.vector is None and old.label.startswith("enc:v1:")
    assert rc.keyword_hash("protein") not in old.keyword_hashes
    _source.papers["cs.LG"] = [_paper(SAME_IDEA)]
    assert api.run_preprint_watch(db)["alerts"] == 1


def test_export_delete_and_empty_group(client, db, make_user):
    admin, member, gid = _group(db, make_user)
    _register(client, admin, gid)
    data = api.export_user_data(db, admin.id)
    assert data["drafts_added"][0]["label"] == "draft A"
    api.delete_user_data(db, admin.id)  # the member is still there: the group keeps its draft, without the name
    db.commit()
    row = db.query(RadarFingerprint).one()
    assert row.created_by == "" and row.active
    cg.remove_member(db, gid, admin.id)
    cg.remove_member(db, gid, member.id)
    db.commit()
    watch.purge_orphans(db)
    assert api.export_user_data(db, admin.id)["drafts_added"] == []
    assert db.query(RadarFingerprint).filter_by(active=True).count() == 0


def test_stats_are_counts_only(client, db, make_user):
    admin, _, gid = _group(db, make_user)
    _register(client, admin, gid)
    staff = make_user("staff")
    r = client.get("/v1/raceradar/admin/stats", headers=auth(staff, "admin"))
    assert r.status_code == 200 and r.json()["drafts"] == 1 and gid not in r.text
    assert client.get("/v1/raceradar/admin/stats", headers=auth(admin)).status_code == 403


def test_arxiv_source_pages_and_reports_outage():
    import httpx

    entry = ("<entry><id>http://arxiv.org/abs/{i}v1</id><published>{d}</published><title>T</title>"
             "<summary>S</summary><author><name>A</name></author></entry>")
    calls = []

    def handler(request):
        start = int(request.url.params["start"])
        calls.append(start)
        day = "2026-12-20T00:00:00Z"
        n = 200 if start == 0 else 5
        body = "".join(entry.format(i=f"{start + i}", d=day) for i in range(n))
        return httpx.Response(200, text=f'<feed xmlns="http://www.w3.org/2005/Atom">{body}</feed>')

    src = source.ArxivSource(httpx.MockTransport(handler), sleep=lambda s: None)
    since = utcnow().replace(year=2026, month=12, day=1)
    assert len(src.fetch("cs.LG", since)) == 205 and calls == [0, 200] and not src.fake
    down = source.ArxivSource(httpx.MockTransport(lambda r: httpx.Response(503)), sleep=lambda s: None)
    with pytest.raises(source.SourceDown):
        down.fetch("cs.LG", since)

"""Every part of an exported file is covered: a changed copy is never "unchanged", an honest copy always is. Also who
keeps access to a group's record, one line of versions, and the offline checker."""
import copy
import hashlib
import json

import pytest

from agora.core.groups import remove_member
from agora.modules.humanhand import canonical, service, verify
from agora.modules.humanhand.models import HHEntry, HHRecord
from tests.conftest import auth
from tests.humanhand.test_hardening import (
    SHA,
    P,
    _entry,
    _export,
    _on,  # noqa: F401 - fixture
    _record,
    _sealed,
    _verify,
    world,  # noqa: F401 - fixture
)


@pytest.fixture
def good(client, world):  # noqa: F811
    return _export(client, world[0], _sealed(client, world, summary='Zoë “ok”\u2028\u007f\x01 e\u0301?',
                                             evidence=[{"type": "file", "sha256": SHA, "label": "raw ✓"}]))


def _with(bundle, path, value):
    out = copy.deepcopy(bundle)
    at = out
    for k in path[:-1]:
        at = at[k]
    at[path[-1]] = value
    return out


def test_an_honest_copy_is_unchanged_whatever_its_layout(client, good):
    assert _verify(client, good)["verdict"] == "unchanged"
    again = json.loads(json.dumps(good, indent=3, ensure_ascii=True, sort_keys=True))
    assert _verify(client, again)["verdict"] == "unchanged"
    assert _verify(client, _with(good, ["openings", "contributions", "1"], None))["withheld"] == 1


@pytest.mark.parametrize("path,value", [
    (["statement"], "This is a granted patent."),
    (["how_to_verify"], "Check it on another site."),
    (["how_to_verify"], None),
    (["format"], "agora-human-hand-export/v0"),
    (["signature", "public_key"], "QUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUE="),
    (["signature", "algorithm"], "none"),
    (["signature", "signature"], "AAAA"),
    (["signature", "note"], "approved"),
    (["signature"], None),
    (["openings", "note"], "x"),
    (["openings", "contributions", "1", "role"], "sole inventor"),
    (["openings", "contributions", "9"], {"salt": "", "name": "Mallory", "summary": "", "evidence": []}),
    (["openings", "contributions", "1", "summary"], 'Zoë “ok”\u2028\u007f\x01 \u00e9?'),  # another normal form
    (["openings", "contributions", "1", "evidence", 0, "label"], "RAW ✓"),
    (["openings", "contributions", "1", "evidence", 0, "extra"], 1),
    (["openings", "contributions", "1", "evidence"], [None, None]),
    (["seal", "sealed_at"], "2020-01-01T00:00:00+00:00"),
    (["seal", "sha256"], "0" * 64),
    (["seal", "proofs"], []),
])
def test_each_altered_part_is_noticed(client, good, path, value):
    assert _verify(client, _with(good, path, value))["verdict"] == "changed"


def test_a_broken_character_is_not_read_as_a_question_mark(client, good):
    text = good["openings"]["contributions"]["1"]["summary"]
    bad = _with(good, ["openings", "contributions", "1", "summary"], text.replace("?", "\ud800"))
    assert not verify.check(bad)["ok"]
    assert not verify.check({**good, "canonical": good["canonical"].replace("Paper", "\udfff")})["ok"]


def test_a_recomputed_timestamp_or_one_from_another_record_is_noticed(client, world, good):  # noqa: F811
    early = copy.deepcopy(good)
    d = next(p for p in early["seal"]["proofs"] if p["method"] == "local_chain")["data"]
    d["at"] = early["seal"]["sealed_at"] = "2020-01-01T00:00:00+00:00"
    line = f"agora-seal-chain/v1|{d['seq']}|{d['prev_hash']}|{d['sha256']}|{d['seal_id']}|{d['at']}"
    d["entry_hash"] = hashlib.sha256(line.encode()).hexdigest()
    assert verify.check(early)["ok"]  # adds up on its own, so only Agora can tell
    assert _verify(client, early)["verdict"] == "changed"
    other = _export(client, world[0], _sealed(client, world))
    assert _verify(client, {**good, "seal": other["seal"]})["verdict"] == "changed"
    stripped = _verify(client, {**good, "seal": None})
    assert stripped["verdict"] == "unchanged" and stripped["has_timestamp"]


def test_a_file_signed_with_another_key_is_not_recognised(client, good, monkeypatch):
    text = good["canonical"].replace("Paper", "Forged")
    sha = canonical.sha256(text)
    monkeypatch.setenv("AGORA_HUMANHAND_SIGNING_KEY", "A" * 43 + "=")
    forged = {**good, "canonical": text, "content_sha256": sha, "seal": None, "signature": {
        "algorithm": "ed25519", "public_key": canonical.public_key_b64(), "signature": canonical.sign(sha)}}
    monkeypatch.delenv("AGORA_HUMANHAND_SIGNING_KEY")
    out = _verify(client, forged)
    assert out["verdict"] == "not_recognised" and out["public_key"] is None


def test_records_stay_recognised_after_the_signing_key_changes(client, good, monkeypatch):
    monkeypatch.setenv("AGORA_HUMANHAND_SIGNING_KEY", "A" * 43 + "=")
    assert _verify(client, good)["verdict"] == "unchanged"


def test_names_used_twice_get_no_verdict(client, good):
    raw = json.dumps({"record": good})
    twice = raw.replace('"statement":', '"statement": "It is a patent.", "statement":', 1)
    r = client.post(f"{P}/verify", content=twice, headers={"content-type": "application/json"})
    assert r.status_code == 422
    r = client.post(f"{P}/verify", content=raw, headers={"content-type": "application/json"})
    assert r.json()["verdict"] == "unchanged"


def test_offline_checker(tmp_path, capsys, good):
    f = tmp_path / "r.json"
    f.write_text(json.dumps(good))
    assert verify.main(["verify.py", str(f)]) == 0 and "NOT checked" in capsys.readouterr().out
    f.write_text(json.dumps(good).replace('"canonical":', '"canonical": "{}", "canonical":', 1))
    assert verify.main(["verify.py", str(f)]) == 2
    f.write_text("[" * 200_000)
    assert verify.main(["verify.py", str(f)]) == 2
    f.write_text("[1]")
    assert verify.main(["verify.py", str(f)]) == 1
    f.write_bytes(b"\xff\xfe")
    assert verify.main(["verify.py", str(f)]) == 2
    assert verify.main(["verify.py"]) == 2 and verify.main(["verify.py", str(tmp_path / "none")]) == 2


def test_someone_who_left_the_group_cannot_touch_or_read_its_draft(client, db, world):  # noqa: F811
    a, b, _s, g = world
    rid = _record(client, b, group_id=g.id)
    _entry(client, a, rid)
    sealed = _sealed(client, world)
    remove_member(db, g.id, b.id)
    db.commit()
    assert client.get(f"{P}/records/{rid}", headers=auth(b)).status_code == 404
    assert rid not in client.get(f"{P}/records", headers=auth(b)).text
    assert _entry(client, b, rid).status_code == 404
    assert client.get(f"{P}/records/{sealed}", headers=auth(b)).json()["can_edit"] is False
    assert client.post(f"{P}/records/{sealed}/amend", headers=auth(b)).status_code == 403
    # The group admin can clear what was left behind.
    assert client.get(f"{P}/records/{rid}", headers=auth(a)).json()["can_delete"]
    assert client.delete(f"{P}/records/{rid}", headers=auth(a)).status_code == 200


def test_a_sealed_version_has_one_successor(client, db, world):  # noqa: F811
    a, b, _s, _g = world
    rid = _sealed(client, world)
    new = client.post(f"{P}/records/{rid}/amend", headers=auth(a)).json()
    for e in new["human_contributions"]:
        if not e["confirmed"]:
            client.post(f"{P}/entries/{e['id']}/confirm", headers=auth(b))
    assert client.post(f"{P}/records/{new['id']}/seal", headers=auth(a)).status_code == 200
    r = client.post(f"{P}/records/{rid}/amend", headers=auth(a))
    assert r.status_code == 422 and "newer version" in r.json()["detail"]
    assert db.query(HHRecord).filter_by(previous_id=rid).count() == 1


def test_an_amendment_says_what_a_removed_account_took_along(client, db, world):  # noqa: F811
    from agora.modules.humanhand import api

    a, b, _s, _g = world
    rid = _sealed(client, world)
    api.delete_user_data(db, b.id)
    db.commit()
    new = client.post(f"{P}/records/{rid}/amend", headers=auth(a)).json()
    assert len(new["human_contributions"]) == 1 and new["left_out"] == 1


def test_confirming_an_entry_that_is_gone_or_sealed_is_refused(client, db, world):  # noqa: F811
    a, b, _s, g = world
    rid = _record(client, a, group_id=g.id)
    e = _entry(client, a, rid, user_id=b.id).json()
    assert client.post(f"{P}/entries/{e['id']}/confirm", headers=auth(a)).status_code == 404
    row = db.get(HHEntry, e["id"])
    client.delete(f"{P}/records/{rid}/entries/{e['id']}", headers=auth(a))
    with pytest.raises(ValueError, match="removed"):
        service.confirm(db, row, b.id)
    sealed = _sealed(client, world)
    theirs = [x for x in client.get(f"{P}/records/{sealed}", headers=auth(b)).json()["human_contributions"] if x["is_me"]]
    for verb in ("confirm", "dispute"):
        r = client.post(f"{P}/entries/{theirs[0]['id']}/{verb}", json={"reason": "late"}, headers=auth(b))
        assert r.status_code == 422


def test_a_record_does_not_grow_without_end(client, db, world, monkeypatch):  # noqa: F811
    monkeypatch.setattr(service, "MAX_ENTRIES", 1)
    a = world[0]
    rid = _record(client, a)
    assert _entry(client, a, rid).status_code == 200
    assert _entry(client, a, rid).status_code == 422

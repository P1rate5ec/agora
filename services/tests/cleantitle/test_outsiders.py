"""A check by someone who only sees the public page tells no more than that page: no evidence addresses."""
from __future__ import annotations

import pytest

from agora.modules.ipregistry import api as ip
from tests.cleantitle.test_reports import _call, _title

EVIDENCE = "https://files.example.org/consent-letters"


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.setenv("AGORA_FLAG_CLEANTITLE", "1")
    monkeypatch.setenv("AGORA_FLAG_IP_TITLES", "1")


def test_evidence_addresses_stay_with_the_people_on_the_title(client, db, make_user):
    owner, outsider = make_user(), make_user()
    top = _title(db, owner, "Top", visibility="public")
    source = _title(db, owner, "Source", None, "dataset", visibility="public")
    ip.add_derived_from(db, top, owner.id, parent_item_id=source, evidence=[EVIDENCE])
    ip.add_derived_from(db, source, owner.id, external={"name": "Web set", "url": "https://example.org/set"}, evidence=[EVIDENCE])
    db.commit()
    page = client.get(f"/v1/ipregistry/titles/{top}", headers={"Authorization": "x"})
    assert page.status_code == 401
    mine = _call(client, "POST", owner, "check", {"item_id": top})
    theirs = _call(client, "POST", outsider, "check", {"item_id": top})
    assert EVIDENCE in str(mine) and EVIDENCE not in str(theirs)
    assert {f["code"] for f in mine["findings"]} == {f["code"] for f in theirs["findings"]}

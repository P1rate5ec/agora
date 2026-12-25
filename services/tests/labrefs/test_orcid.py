"""The ORCID employment client against the public API's v3.0 shape (no network: a mock transport)."""
from __future__ import annotations

import httpx
import pytest

from agora.modules.labrefs import orcid

from .lab import _flag, iD, w  # noqa: F401

ME = iD(100)


def _entry(org, department="", role="", client="0000-UNI", **source):
    return {"summaries": [{"employment-summary": {
        "organization": {"name": org, "address": {"city": "X", "country": "CA"}}, "department-name": department, "role-title": role,
        "source": {"source-orcid": None, "source-client-id": {"path": client} if client else None, "source-name": {"value": org},
                   "assertion-origin-orcid": None, **source}}}]}


def _client(body, status=200, seen=None):
    def handle(request):
        if seen is not None:
            seen.append(request)
        return httpx.Response(status, json=body)

    return orcid.OrcidEmploymentClient(transport=httpx.MockTransport(handle))


@pytest.fixture(autouse=True)
def _reset():
    yield
    orcid.set_client(None)


def test_reads_the_public_record():
    seen = []
    got = _client({"affiliation-group": [
        _entry("Lab University", "Head Lab", "Postdoc"),
        _entry("Self Said", client=None, **{"source-orcid": {"path": ME}}),
        _entry("Said For Them", **{"assertion-origin-orcid": {"path": ME}}),
        {"summaries": [{"employment-summary": {"organization": None, "source": None}}]}]}, seen=seen).employments(ME)
    assert [(e.organisation, e.asserted_by_org) for e in got] == [("Lab University", True), ("Self Said", False), ("Said For Them", False)]
    assert str(seen[0].url) == f"https://pub.orcid.org/v3.0/{ME}/employments" and seen[0].headers["accept"] == "application/json"
    assert "agora" not in str(seen[0].url).lower()


@pytest.mark.parametrize("status", [404, 409])
def test_no_record(status):
    assert _client({}, status).employments(ME) == []


def test_bad_ids_never_leave():
    for bad in ("../x", "", ME[:-1] + ("0" if ME[-1] != "0" else "1"), ME + "/works"):
        with pytest.raises(ValueError):
            _client({}).employments(bad)


def test_one_switch_and_a_stand_in_by_default(monkeypatch):
    monkeypatch.delenv("AGORA_INTEGRATIONS_LIVE", raising=False)
    assert orcid.provider_mode() == "fake" and orcid.client().employments(ME) == []
    monkeypatch.setenv("AGORA_INTEGRATIONS_LIVE", "1")
    assert orcid.provider_mode() == "real" and isinstance(orcid.client(), orcid.OrcidEmploymentClient)


@pytest.mark.parametrize(("entry", "ok"), [
    (_entry("Lab University", "Head Lab"), True),
    (_entry("lab  university", "", "Postdoc, Head Lab"), True),
    (_entry("Lab University", "Department of Physics"), False),  # the institution, not the lab
    (_entry("Other University", "Head Lab"), False),
    (_entry("Lab University", "Head Lab", client=None, **{"source-orcid": {"path": ME}}), False),  # they wrote it themselves
])
def test_as_evidence(w, make_user, entry, ok):  # noqa: F811
    u = make_user(orcid=iD(600))
    orcid.set_client(_client({"affiliation-group": [entry]}))
    assert w.claim(u, evidence="orcid_employment").status_code == (201 if ok else 400)


def test_orcid_being_down_is_said_plainly(w, make_user):  # noqa: F811
    orcid.set_client(_client({}, 500))
    r = w.claim(make_user(orcid=iD(601)), evidence="orcid_employment")
    assert r.status_code == 503 and "try again later" in r.json()["detail"]


@pytest.mark.parametrize(("name", "institution", "says_which"), [
    ("Rivera Lab", "Lab University", True), ("Laboratory of Dr. Li", "Lab University", True), ("NeuroNest", "Lab University", True),
    ("Department", "", False), ("Department of Chemistry", "Lab University", False), ("The Lab", "", False),
    ("Lab University Research Group", "Lab University", False), ("Unit 4", "", False), ("Institute of Applied Physics", "", False),
    ("Cognitive Neuroscience Lab", "", False),
])
def test_a_name_any_lab_could_have_is_no_evidence(name, institution, says_which):
    from agora.modules.labrefs.evidence import distinctive

    assert distinctive(name, institution) is says_which


def test_a_department_wide_name_verifies_nobody(w, make_user):  # noqa: F811
    r = w.post(w.asker, "/labs", {"name": "Department", "pi_orcid": iD(2), "institution": "Lab University"})
    assert r.status_code == 400 and "own name" in r.json()["detail"]
    lab = w.ok(w.post(w.asker, "/labs", {"name": "Department of Chemistry", "pi_orcid": iD(2), "institution": "Lab University"}), 201)
    orcid.set_client(_client({"affiliation-group": [_entry("Lab University", "Department of Chemistry")]}))
    r = w.post(make_user(orcid=iD(600)), f"/labs/{lab['id']}/affiliations", {"status": "former", "evidence": "orcid_employment"})
    assert r.status_code == 400

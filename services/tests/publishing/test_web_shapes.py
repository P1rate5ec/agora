"""The web client's types (web/src/lib/api/publishing.ts) name only fields the real routes answer with."""
import re
from pathlib import Path

import pytest

from agora.modules.publishing import journals as jm
from tests.publishing.helpers import Api, invite_and_accept

CLIENT = Path(__file__).resolve().parents[3] / "web/src/lib/api/publishing.ts"


def _fields(name: str) -> set[str]:
    """Required top-level fields of an exported interface, with those it extends."""
    m = re.search(rf"export interface {name}(?: extends ([\w, ]+))? \{{", src := CLIENT.read_text())
    assert m, name
    depth, i, top = 1, m.end(), ""
    while depth:
        c = src[i]
        depth += (c in "{(") - (c in "})")
        top += c if depth == 1 and c not in "})" else " " if depth else ""
        i += 1
    top = re.sub(r"/\*.*?\*/|//.*", "", top, flags=re.DOTALL)
    out = {f for f, opt in re.findall(r"(?:^|;)\s*(\w+)(\??):", top) if not opt}
    for parent in (m.group(1) or "").split(","):
        out |= _fields(parent.strip()) if parent.strip() else set()
    return out


def _has(name: str, answer: dict) -> None:
    assert (want := _fields(name)) and not want - set(answer), f"{name}: {sorted(want - set(answer))} not in the answer"


@pytest.mark.skipif(not CLIENT.exists(), reason="web client not in this checkout")
def test_every_answer_has_what_the_screens_read(client, db, posted, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_FLAG_JOURNALS", "1")
    ada, alan, rev, admin = Api(client, posted.a1), Api(client, posted.a2), Api(client, make_user("Rev")), Api(client, make_user("Adm"), "admin")
    m = f"/manuscripts/{posted.mid}"
    ms = ada.get(m)
    _has("Manuscript", ms)
    _has("Version", ms["versions"][0])
    _has("AuthorRow", ms["authors"][0])
    _has("Deposit", ms["deposits"][0])
    _has("ManuscriptRow", ada.get("/manuscripts")[0])
    _has("Version", ada.get(f"{m}/versions/1"))
    _has("Diff", ada.get(f"{m}/diff?old=1&new=1"))
    report = ada.get(f"{m}/integrity")
    _has("Integrity", report)
    for part in ("similarity", "figures", "references"):
        assert "status" in report[part]
    iid = invite_and_accept(ada, rev, posted.mid, anonymous=True)
    _has("RoundState", ada.get(f"{m}/invitations"))
    _has("InvitationRow", rev.get("/invitations/mine")[0])
    _has("Invitation", rev.get(f"/invitations/{iid}"))
    _has("ReviewCopy", rev.get(f"/invitations/{iid}/manuscript"))
    _has("Review", rev.post(f"/invitations/{iid}/review", 201, recommendation="minor", summary="Sound work."))
    ada.post(f"{m}/close-round")
    _has("Review", ada.get(f"{m}/reviews")[0])
    _has("Badge", ada.get(f"{m}/badges")[0])
    page = client.get(f"/v1/publishing/public/papers/{posted.mid}").json()
    _has("PublicPaper", page)
    assert {"reviewer", "signed", "responses", "doi_status", "is_test"} <= set(page["reviews"][0])

    j = admin.post("/journals", 201, name="J", field="x", policies=dict.fromkeys(jm.POLICY_KEYS, "Written."))["id"]
    eds = [Api(client, make_user(n)) for n in ("A", "B", "C")]
    for e, role in zip(eds, jm.ROLES, strict=True):
        admin.post(f"/journals/{j}/board", 201, user_id=e.user.id, role=role)
        e.post(f"/journals/{j}/board/answer", 204, accept=True)
    admin.post(f"/journals/{j}/activate", issn="2049-3630")
    _has("JournalRow", ada.get("/journals")[0])
    one = eds[0].get(f"/journals/{j}")
    _has("Journal", one)
    _has("BoardPerson", one["board"][0])
    _has("Candidate", eds[0].get(f"/journals/{j}/candidates")[0])
    sid = ada.post(f"/journals/{j}/submit", 201, manuscript_id=posted.mid)["id"]
    _has("Submission", ada.get(f"{m}/submissions")[0])
    _has("SubmissionRow", eds[0].get(f"/journals/{j}/submissions")[0])
    desk = eds[0].get(f"/journals/{j}/submissions/{sid}")
    _has("Desk", desk)
    assert {"title", "abstract", "format", "doi", "authors", "version", "content", "references"} <= set(desk["paper"])
    eds[0].post(f"/journals/{j}/submissions/{sid}/decision", 201, decision="accept", reasoning="The reviews are clear and convincing.")
    for a in (ada, alan):
        a.post(f"/journals/{j}/submissions/{sid}/consent")
    eds[0].post(f"/journals/{j}/submissions/{sid}/publish")
    _has("Article", ada.get(f"/journals/{j}")["articles"][0])


def test_suggestions_have_what_the_screen_reads(client, db, posted, make_user, monkeypatch):
    from agora.modules.matching import api as matching

    rev = make_user("Rev")
    monkeypatch.setattr(matching, "search_people", lambda *a, **k: [{"user_id": rev.id, "score": 0.5, "why": "x"}])
    s = Api(client, posted.a1).get(f"/manuscripts/{posted.mid}/reviewers/suggest")
    if s["candidates"]:
        _has("Suggestion", s["candidates"][0])
    assert "excluded_count" in s

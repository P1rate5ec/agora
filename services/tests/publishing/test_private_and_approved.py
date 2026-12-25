"""Two promises. (1) No report, list or message tells anybody that another group's unposted text exists. (2) Nothing is
posted that the listed authors did not approve in exactly that form, and only an author posts."""
import json

import pytest

from agora.core import groups
from agora.modules.publishing import models as m
from tests.conftest import auth
from tests.publishing.helpers import Api, reviewed
from tests.publishing.test_erasure import _delete
from tests.publishing.test_integrity import BASE, _img, _png
from tests.publishing.test_journal_flow import WHY, _flag, adm, journal  # noqa: F401 (fixtures)

SECRET = "Unannounced discovery"


def _figure(client, who, mid, name="fig.png", seed=3):
    r = client.post(f"/v1/publishing/manuscripts/{mid}/figures", headers=who.h, files={"file": (name, _png(_img(seed)), "image/png")})
    assert r.status_code == 201, r.text


def _confirmed(ada, others, gid, title="A study", content="# A study", **extra):
    """A manuscript every author confirmed, not posted yet."""
    mid = ada.post("/manuscripts", 201, group_id=gid, title=title, abstract="We study things.", content=content, **extra)["id"]
    ada.post(f"/manuscripts/{mid}/authors/sync", manual=[{"user_id": u.user.id} for u in (ada, *others)])
    ada.post(f"/manuscripts/{mid}/ready")
    for u in (ada, *others):
        u.post(f"/manuscripts/{mid}/authors/confirm")
    return mid


@pytest.fixture
def two_groups(client, db, world, make_user):
    """Eve's group holds an unposted manuscript; Ada's group writes the same text and uses the same figure later."""
    eve, ada, alan = Api(client, make_user("Eve")), Api(client, world.a1), Api(client, world.a2)
    g = groups.create_group(db, "Other lab", eve.user.id, [])
    db.commit()
    return type("T", (), {"eve": eve, "ada": ada, "alan": alan, "other": g.id, "gid": world.g.id, "w": world})


def _secret(client, t, **kw):
    mid = t.eve.post("/manuscripts", 201, group_id=t.other, title=SECRET, content=BASE, **kw)["id"]
    _figure(client, t.eve, mid, "secret-figure.png")
    return mid


def _quiet(report, *words):
    text = json.dumps(report)
    assert not [w for w in (SECRET, "secret-figure", "nother group", *words) if w in text], text
    assert report["similarity"]["matches"] == [] and report["similarity"]["max_overlap"] == 0
    assert report["similarity"]["status"] == report["figures"]["status"] == "ok" and report["figures"]["duplicates"] == []
    assert not [f for f in report["flags"] if f.startswith("similarity") or f == "duplicate_figure"]


def test_same_report_with_and_without_a_private_twin(client, two_groups):
    """The strongest form: the report is identical whether or not the other draft exists."""
    t = two_groups
    twin = _secret(client, t)
    mid = _confirmed(t.ada, [t.alan], t.gid, content=BASE)
    _figure(client, t.ada, mid)
    with_twin = t.ada.get(f"/manuscripts/{mid}/integrity")
    _quiet(with_twin, twin)
    t.eve.delete(f"/manuscripts/{twin}")
    assert t.ada.get(f"/manuscripts/{mid}/integrity") == with_twin


def test_editor_never_learns_of_an_unposted_twin(client, db, two_groups, journal, make_user):  # noqa: F811
    t = two_groups
    twin = _secret(client, t)
    own = t.ada.post("/manuscripts", 201, group_id=t.gid, title="Our next secret paper", content=BASE)["id"]
    _figure(client, t.ada, own, "next-secret.png")
    mid = _confirmed(t.ada, [t.alan], t.gid, content=BASE)
    _figure(client, t.ada, mid)
    author = t.ada.get(f"/manuscripts/{mid}/integrity")
    assert twin not in json.dumps(author) and SECRET not in json.dumps(author)
    assert [x["manuscript_id"] for x in author["similarity"]["matches"]] == [own]  # the group's own work is no secret to it
    t.ada.post(f"/manuscripts/{mid}/preprint", 201)
    reviewed(t.ada, Api(client, make_user("Rev")), mid)
    sid = t.ada.post(f"{journal.url}/submit", 201, manuscript_id=mid)["id"]
    for editor in (journal.chief, journal.handler, journal.member):
        report = editor.get(f"{journal.url}/submissions/{sid}")["integrity"]
        _quiet(report, twin, own, "Our next secret paper", "next-secret")
        assert report["similarity"]["compared_with"] == 0  # not even counted


def test_posted_papers_are_named_but_not_their_unposted_parts(client, two_groups):
    """A posted paper of another group may be named. Its unposted revision, its figure files and figures added after
    posting stay private."""
    t = two_groups
    theirs = _confirmed(t.eve, [], t.other, "Public paper", BASE)
    _figure(client, t.eve, theirs, "secret-figure.png", seed=3)
    t.eve.post(f"/manuscripts/{theirs}/preprint", 201)
    other = " ".join(f"zeta{i} omega{i * 3}" for i in range(300))
    t.eve.post(f"/manuscripts/{theirs}/versions", 201, content=other)
    _figure(client, t.eve, theirs, "later.png", seed=9)

    def mine(content, seed):
        mid = t.ada.post("/manuscripts", 201, group_id=t.gid, title="Mine", content=content)["id"]
        _figure(client, t.ada, mid, seed=seed)
        rep = t.ada.get(f"/manuscripts/{mid}/integrity")
        t.ada.delete(f"/manuscripts/{mid}")
        return rep

    seen = mine(BASE, 3)
    assert seen["similarity"]["matches"][0]["manuscript_id"] == theirs and seen["similarity"]["max_overlap"] > 0.9
    assert seen["figures"]["duplicates"][0]["matches"] == 'a figure in "Public paper"'
    assert "secret-figure" not in json.dumps(seen)
    _quiet(mine(other, 9))


def test_an_author_who_left_the_group_no_longer_sees_its_drafts(client, db, two_groups):
    t = two_groups
    own = t.ada.post("/manuscripts", 201, group_id=t.gid, title="Group secret", content=BASE)["id"]
    mid = _confirmed(t.ada, [t.alan], t.gid, content=BASE)
    groups.remove_member(db, t.gid, t.alan.user.id)
    db.commit()
    assert own in json.dumps(t.ada.get(f"/manuscripts/{mid}/integrity"))
    _quiet(t.alan.get(f"/manuscripts/{mid}/integrity"), own, "Group secret")


def test_editors_only_see_posted_text(client, two_groups, journal, make_user):  # noqa: F811
    """A reviewed paper whose newest revision is not posted: editors can neither find, pick nor read that revision."""
    t = two_groups
    ada, alan, chief = t.ada, t.alan, journal.chief
    mid = _confirmed(ada, [alan], t.gid)
    ada.post(f"/manuscripts/{mid}/preprint", 201)
    reviewed(ada, Api(client, make_user("Rev")), mid)
    ada.post(f"/manuscripts/{mid}/revision", 201, content="# Unposted new results")
    ada.post(f"/manuscripts/{mid}/close-round")
    assert chief.get(f"{journal.url}/candidates") == []
    no = chief.post(f"{journal.url}/submissions", 409, manuscript_id=mid)
    assert no == chief.post(f"{journal.url}/submissions", 409, manuscript_id="nope")
    assert "submit_journal" not in ada.get(f"/manuscripts/{mid}")["can"]
    assert "post" in ada.post(f"{journal.url}/submit", 409, manuscript_id=mid)["detail"]
    for u in (ada, alan):
        u.post(f"/manuscripts/{mid}/authors/confirm")
    ada.post(f"/manuscripts/{mid}/preprint", 201)
    assert [c["id"] for c in chief.get(f"{journal.url}/candidates")] == [mid]
    sid = chief.post(f"{journal.url}/submissions", 201, manuscript_id=mid)["id"]
    # after "revise" the same rule holds, so what is accepted and published is a version the public can read
    journal.handler.post(f"{journal.url}/submissions/{sid}/decision", 201, decision="revise", reasoning=WHY)
    ada.post(f"/manuscripts/{mid}/revision", 201, content="# Third text")
    ada.post(f"/manuscripts/{mid}/close-round")
    assert "post" in ada.post(f"{journal.url}/submissions/{sid}/resubmit", 409)["detail"]
    for u in (ada, alan):
        u.post(f"/manuscripts/{mid}/authors/confirm")
    ada.post(f"/manuscripts/{mid}/preprint", 201)
    ada.post(f"{journal.url}/submissions/{sid}/resubmit")
    journal.handler.post(f"{journal.url}/submissions/{sid}/decision", 201, decision="accept", reasoning=WHY)
    for u in (ada, alan):
        u.post(f"{journal.url}/submissions/{sid}/consent")
    chief.post(f"{journal.url}/submissions/{sid}/publish")
    assert client.get(f"/v1/publishing/public/papers/{mid}").json()["content"] == "# Third text"


# ---- approval ----

def _public(client, mid, want=200):
    r = client.get(f"/v1/publishing/public/papers/{mid}")
    assert r.status_code == want, r.text
    return r.json()


@pytest.mark.parametrize("change", ["title", "text", "authors", "reopen"])
def test_a_prepared_package_dies_with_the_approval(client, two_groups, change):
    """Prepared for arXiv with everybody's yes, changed afterwards: reporting it as posted must not make the changed,
    unapproved details public."""
    t = two_groups
    ada, mid = t.ada, _confirmed(t.ada, [t.alan], t.gid)
    dep = ada.post(f"/manuscripts/{mid}/preprint", 201, target="arxiv")["id"]
    if change == "title":
        ada.patch(f"/manuscripts/{mid}", title="Alan never saw this title")
    elif change == "text":
        ada.post(f"/manuscripts/{mid}/versions", 201, content="# other")
    elif change == "authors":
        ada.post(f"/manuscripts/{mid}/authors/sync", manual=[{"user_id": ada.user.id}])
    else:
        ada.post(f"/manuscripts/{mid}/reopen")
    ada.post(f"/manuscripts/{mid}/deposits/{dep}/confirm", 409, identifier="2612.00001")
    _public(client, mid, 404)
    assert ada.get(f"/manuscripts/{mid}")["deposits"] == [] and ada.get(f"/manuscripts/{mid}")["doi"] is None


def test_a_new_package_carries_the_approved_details(two_groups):
    t = two_groups
    ada, mid = t.ada, _confirmed(t.ada, [t.alan], t.gid)
    ada.post(f"/manuscripts/{mid}/preprint", 201, target="arxiv")
    ada.patch(f"/manuscripts/{mid}", title="Corrected title")
    ada.post(f"/manuscripts/{mid}/ready")
    for u in (ada, t.alan):
        u.post(f"/manuscripts/{mid}/authors/confirm")
    assert ada.post(f"/manuscripts/{mid}/preprint", 201, target="arxiv")["package"]["metadata"]["title"] == "Corrected title"


def test_approval_is_for_what_the_author_saw(two_groups):
    """Title, licence or author list changed while the page was open: the old page's "I agree" does not count."""
    t = two_groups
    ada, alan, mid = t.ada, t.alan, _confirmed(t.ada, [t.alan], t.gid)
    seen = alan.get(f"/manuscripts/{mid}")
    for change in ({"title": "Swapped title"}, {"license": "CC0-1.0"}, {"references": ["New one"]}):
        ada.patch(f"/manuscripts/{mid}", **change)
        ada.post(f"/manuscripts/{mid}/ready")
        body = {"version_id": seen["versions"][-1]["id"], "approval": seen["approval"]}
        assert "changed" in alan.post(f"/manuscripts/{mid}/authors/confirm", 409, **body)["detail"]
        seen = alan.get(f"/manuscripts/{mid}")
        assert "confirm" in seen["can"]
    ada.post(f"/manuscripts/{mid}/authors/sync", manual=[{"user_id": alan.user.id}, {"user_id": ada.user.id}])
    ada.post(f"/manuscripts/{mid}/ready")
    alan.post(f"/manuscripts/{mid}/authors/confirm", 409, approval=seen["approval"])
    alan.post(f"/manuscripts/{mid}/authors/confirm", approval=alan.get(f"/manuscripts/{mid}")["approval"])


def test_only_an_author_posts_and_nothing_goes_out_early(client, two_groups, _fake_clients):
    t = two_groups
    ada, alan, member = t.ada, t.alan, Api(client, t.w.m)
    mid = ada.post("/manuscripts", 201, group_id=t.gid, title="T", abstract="A", content="v1")["id"]
    ada.post(f"/manuscripts/{mid}/authors/sync", manual=[{"user_id": ada.user.id}, {"user_id": alan.user.id}])
    for target in ("zenodo", "arxiv"):
        ada.post(f"/manuscripts/{mid}/preprint", 409, target=target)  # a draft
    member.post(f"/manuscripts/{mid}/ready")
    ada.post(f"/manuscripts/{mid}/authors/confirm")
    member.post(f"/manuscripts/{mid}/authors/confirm", 403)
    for target in ("zenodo", "arxiv"):
        ada.post(f"/manuscripts/{mid}/preprint", 403, target=target)  # Alan has not said yes
    alan.post(f"/manuscripts/{mid}/authors/confirm")
    member.post(f"/manuscripts/{mid}/preprint", 403)
    t.eve.post(f"/manuscripts/{mid}/preprint", 404)
    dep = ada.post(f"/manuscripts/{mid}/preprint", 201, target="arxiv")["id"]
    member.post(f"/manuscripts/{mid}/deposits/{dep}/confirm", 403, identifier="2612.00001")
    _public(client, mid, 404)
    assert _fake_clients.zenodo.depositions == {}
    ada.post(f"/manuscripts/{mid}/preprint", 201)
    stored = list(_fake_clients.zenodo.depositions.values())
    assert [(d["files"], d["metadata"]["title"]) for d in stored] == [({"manuscript.md": b"v1"}, "T")]
    # a later version: nobody's old yes counts, and the public keeps seeing the approved one
    member.post(f"/manuscripts/{mid}/versions", 201, content="v2")
    ada.post(f"/manuscripts/{mid}/authors/confirm")
    ada.post(f"/manuscripts/{mid}/preprint", 403)
    assert _public(client, mid)["content"] == "v1" and len(_public(client, mid)["versions"]) == 1
    ada.patch(f"/manuscripts/{mid}", 409, title="Other")


def test_someone_whose_account_is_gone_is_not_listed_on_text_they_never_saw(client, db, posted, _fake_clients):
    ada, mid = Api(client, posted.a1), posted.mid
    _delete(db, posted.a2.id)
    names = lambda: [(a["name"], a["earlier_only"]) for a in _public(client, mid)["authors"]]
    assert names() == [("Ada Lovelace", False), ("Alan Turing", False)]  # Alan approved version 1
    ada.post(f"/manuscripts/{mid}/versions", 201, content="# text Alan never saw")
    view = ada.get(f"/manuscripts/{mid}")
    assert view["authors"][1]["gone"] and not view["authors"][1]["confirmed"] and view["waiting_for"] == ["Ada Lovelace"]
    ada.post(f"/manuscripts/{mid}/authors/confirm")
    ada.post(f"/manuscripts/{mid}/preprint", 201)
    md = list(_fake_clients.zenodo.depositions.values())[-1]["metadata"]
    assert [c["name"] for c in md["creators"]] == ["Ada Lovelace"] and "Alan Turing" in md["notes"]
    assert names() == [("Ada Lovelace", False), ("Alan Turing", True)]


def test_agents_cannot_confirm_or_post(client, db, two_groups, make_user):
    t = two_groups
    bot = make_user("Bot", is_agent=True)
    groups.add_member(db, t.gid, bot.id)
    db.commit()
    mid = _confirmed(t.ada, [t.alan], t.gid)
    for path in ("authors/confirm", "preprint", "ready"):
        assert client.post(f"/v1/publishing/manuscripts/{mid}/{path}", headers=auth(bot), json={}).status_code == 403
    assert db.query(m.PubDeposit).count() == 0

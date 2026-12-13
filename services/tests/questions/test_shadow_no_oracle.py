"""Review C1: write-time shadowing must never be observable by anyone but the shadowed person.

Converted from the reviewer's PoCs (/tmp/review-poc/test_shadow_oracles.py), now asserting the correct behaviour, plus
a property test that builds the same scenario with and without the block and diffs the full JSON a prober (the
writer) and an uninvolved third party see across lists (every sort and filter), detail, similar, search, export and
notifications.
"""
from __future__ import annotations

import re
from typing import Any

import pytest

from agora.modules.moderation import safety
from agora.modules.moderation import service as mod_service
from tests.conftest import auth
from tests.questions.helpers import BASE, answer, ask, connect, get, listing, notes, teen

SORTS = ("hot", "new", "top", "active", "unanswered", "controversial")


def _count(client, user, qid):
    return get(client, user, qid)["answer_count"]


# ---------------------------------------------------------------- the reviewer's PoCs, inverted
def test_blocking_a_suspect_and_answering_does_not_unmask_the_anonymous_asker(client, db, make_user):
    secret, decoy, prober = make_user("Secret"), make_user("Decoy"), make_user("Prober")
    q = ask(client, secret, title="Is it normal for a PI to sit on kelp data for years?", anonymous=True)
    mod_service.block(db, prober.id, decoy.id); db.commit()
    pid = answer(client, prober, q["id"], body="Probe one, sorry, deleting")["post_id"]
    assert _count(client, prober, q["id"]) == 1
    client.delete(f"{BASE}/posts/{pid}", headers=auth(prober))
    assert _count(client, prober, q["id"]) == 0
    mod_service.block(db, prober.id, secret.id); db.commit()
    pid2 = answer(client, prober, q["id"], body="Probe two, sorry, deleting")["post_id"]
    d = get(client, prober, q["id"])
    assert d["answer_count"] == 1 and len(d["answers"]) == 1  # same as for the decoy: nothing learned
    # the asker cannot see it, and their own view is self-consistent
    own = get(client, secret, q["id"])
    assert own["answers"] == [] and own["answer_count"] == 0
    # deleting the probe leaves the same trace either way
    client.delete(f"{BASE}/posts/{pid2}", headers=auth(prober))
    assert _count(client, prober, q["id"]) == 0 and _count(client, secret, q["id"]) == 0


def test_writing_anonymously_never_reveals_a_mute(client, db, make_user):
    author, writer = make_user("Author"), make_user("Writer")
    q = ask(client, author, title="Which buffer works best for kelp extractions?")
    safety.mute(db, author.id, writer.id); db.commit()
    answer(client, writer, q["id"], body="Try a CTAB buffer with PVP", anonymous=True)
    assert _count(client, writer, q["id"]) == 1
    answer(client, writer, q["id"], body="Named follow up answer here")
    assert _count(client, writer, q["id"]) == 2


def test_third_parties_never_see_a_count_mismatch(client, db, make_user):
    secret, blocked, other = make_user("Secret"), make_user("Blocked"), make_user("Other")
    q = ask(client, secret, title="How do labs share kelp tank data safely?", anonymous=True)
    mod_service.block(db, secret.id, blocked.id); db.commit()
    answer(client, blocked, q["id"], body="Use a data trust agreement", anonymous=False)
    d = get(client, other, q["id"])
    assert d["answer_count"] == 1 and len(d["answers"]) == 1


def test_active_sort_is_bumped_by_a_shadowed_post_for_everyone_else(client, db, make_user):
    secret, prober, x = make_user("Secret"), make_user("Prober"), make_user("X")
    q1 = ask(client, secret, title="Anonymous kelp question number one here", anonymous=True)
    q2 = ask(client, x, title="Another kelp question number two here")
    mod_service.block(db, prober.id, secret.id); db.commit()
    answer(client, prober, q1["id"], body="Probe answer for ordering test")
    ids = [i["id"] for i in listing(client, prober, sort="active")]
    assert ids.index(q1["id"]) < ids.index(q2["id"])
    # the shadowed asker's own order ignores the post they cannot see
    ids = [i["id"] for i in listing(client, secret, sort="active")]
    assert ids.index(q2["id"]) < ids.index(q1["id"])
    unanswered = [i["id"] for i in listing(client, secret, sort="unanswered")]
    assert q1["id"] in unanswered
    assert q1["id"] not in [i["id"] for i in listing(client, prober, sort="unanswered")]


# ---------------------------------------------------------------- review L1
def test_deleting_a_shadowed_post_never_reveals_its_replies_to_the_shadowed_person(client, db, make_user):
    secret, blocked, other = make_user("Secret"), make_user("Blocked"), make_user("Other")
    q = ask(client, secret, title="How do labs share kelp tank data safely?", anonymous=True)
    mod_service.block(db, secret.id, blocked.id); db.commit()
    pid = answer(client, blocked, q["id"], body="Use a data trust agreement")["post_id"]
    answer(client, other, q["id"], body="Agreed, a reply from other", parent_id=pid, kind="reply")
    before = notes(db, secret)
    assert get(client, secret, q["id"])["answers"] == []
    client.delete(f"{BASE}/posts/{pid}", headers=auth(blocked))
    assert get(client, secret, q["id"])["answers"] == []
    assert len(notes(db, secret)) == len(before)  # the reply under a hidden post never notified them either


# ---------------------------------------------------------------- review L10
def test_deactivation_does_not_make_anonymous_content_vanish(client, db, make_user):
    from agora.core.models import User

    author, reader = make_user("Author"), make_user("Reader")
    anon = ask(client, author, title="An anonymous question about kelp funding", anonymous=True)
    named = ask(client, author, title="A named question about kelp funding here")
    u = db.get(User, author.id)
    u.status = "deactivated"
    db.commit()
    seen = {i["id"] for i in listing(client, reader, sort="new")}
    assert anon["id"] in seen and named["id"] not in seen
    get(client, reader, anon["id"])


# ---------------------------------------------------------------- property: full-JSON diff
_VOLATILE = re.compile(r"\d{4}-\d\d-\d\dT[\d:.+]+")


def _scrub(x: Any, ids: dict[str, str]) -> Any:
    """Replace ids and timestamps by stable placeholders, so two separately built worlds compare."""
    if isinstance(x, dict):
        return {k: _scrub(v, ids) for k, v in x.items() if k not in ("created_at", "last_activity_at", "edited_at")}
    if isinstance(x, list):
        return [_scrub(v, ids) for v in x]
    if isinstance(x, str):
        if x in ids:
            return ids[x]
        for real, alias in ids.items():
            x = x.replace(real, alias)
        return _VOLATILE.sub("<t>", x)
    return x


def _world(client, db, make_user, relation: str, writer_anon: bool) -> dict[str, Any]:
    """Asker S asks anonymously; prober P writes an answer and a reply; third party T and follower F read.
    `relation`: none | p_blocks_s | s_blocks_p | s_mutes_p | teen (P is a 13-17 member who may not reach the adult
    S) | teen_ok (the same, but P and S are connected, so the rule allows contact)."""
    s = make_user("S")
    p = teen(make_user, "P") if relation.startswith("teen") else make_user("P")
    t, f = make_user("T"), make_user("F")
    if relation == "teen_ok":
        connect(db, s, p)
    other = make_user("O")
    q_other = ask(client, other, title="A different kelp question for ordering checks")
    q = ask(client, s, title="Which kelp strain survives warm summer tanks?", anonymous=True)
    client.put(f"{BASE}/{q['id']}/follow", json={"on": True}, headers=auth(f))
    if relation == "p_blocks_s":
        mod_service.block(db, p.id, s.id)
    elif relation == "s_blocks_p":
        mod_service.block(db, s.id, p.id)
    elif relation == "s_mutes_p":
        safety.mute(db, s.id, p.id)
    db.commit()
    a = answer(client, p, q["id"], body="Saccharina from the northern stock does", anonymous=writer_anon)
    pid = a["post_id"]
    r = answer(client, p, q["id"], body="And keep the tank below 16C", parent_id=pid, kind="reply",
               anonymous=writer_anon)
    # T (an adult stranger) cannot see a younger P's post, so in the teen worlds T replies to the question instead
    t_reply = answer(client, t, q["id"], body="Seconding the northern stock", kind="reply",
                     **({} if relation.startswith("teen") else {"parent_id": pid}))
    client.put(f"{BASE}/posts/{pid}/vote", json={"value": 1}, headers=auth(f))
    edit = client.patch(f"{BASE}/posts/{r['post_id']}", json={"body": "And keep the tank below 15C"},
                        headers=auth(p)).json()
    ids = {s.id: "S", p.id: "P", t.id: "T", f.id: "F", other.id: "O", q["id"]: "Q", q_other["id"]: "QO",
           pid: "A", r["post_id"]: "R", t_reply["post_id"]: "TR"}

    own = {q["id"], q_other["id"]}

    def mine(items: list[dict[str, Any]]) -> list[dict[str, Any]]:  # both worlds share one database
        return [i for i in items if i["id"] in own]

    def view(user) -> dict[str, Any]:
        out: dict[str, Any] = {"detail": get(client, user, q["id"]),
                               "lists": {srt: mine(listing(client, user, sort=srt)) for srt in SORTS},
                               "mine": mine(listing(client, user, scope="mine")),
                               "following": mine(listing(client, user, scope="following")),
                               "similar": mine(client.get(f"{BASE}/similar", params={"title": "kelp strain warm tanks"},
                                                          headers=auth(user)).json()["items"]),
                               "search": mine(client.get("/v1/search", params={"q": "kelp strain", "type": "questions"},
                                                         headers=auth(user)).json().get("results") or []),
                               "notes": sorted((n.kind, n.title) for n in notes(db, user))}
        from agora.modules.questions import api as qapi

        exp = qapi.export_user_data(db, user.id)
        out["export"] = {"posts": exp["posts"], "questions": exp["questions"]}
        return out

    snap = {"P": view(p), "T": view(t), "F": view(f), "edit": edit, "ids": ids}
    # deleting afterwards must also look the same to the writer and to third parties
    client.delete(f"{BASE}/posts/{pid}", headers=auth(p))
    snap["P_after_delete"] = view(p)
    snap["T_after_delete"] = view(t)
    return snap


@pytest.mark.parametrize("writer_anon", [False, True])
@pytest.mark.parametrize("relation", ["p_blocks_s", "s_blocks_p", "s_mutes_p", "teen"])
def test_shadowing_is_invisible_to_the_writer_and_third_parties(client, db, make_user, relation, writer_anon, monkeypatch):
    monkeypatch.setenv("AGORA_MIN_AGE", "13")  # a younger member (13-17) is a member only while the minimum is 13
    base = _world(client, db, make_user, "teen_ok" if relation == "teen" else "none", writer_anon)
    shadowed = _world(client, db, make_user, relation, writer_anon)
    for who in ("P", "T", "F", "edit", "P_after_delete", "T_after_delete"):
        a, b = _scrub(base[who], base["ids"]), _scrub(shadowed[who], shadowed["ids"])
        assert a == b, f"{relation}/{who} differs"


def test_erasure_takes_the_member_out_of_every_shadow_list(client, db, make_user):
    from agora.modules.questions import api as qapi
    from agora.modules.questions.models import QuestionPost

    secret, blocked = make_user("Secret"), make_user("Blocked")
    q = ask(client, secret, title="How do labs share kelp tank data safely?", anonymous=True)
    mod_service.block(db, secret.id, blocked.id); db.commit()
    pid = answer(client, blocked, q["id"], body="Use a data trust agreement")["post_id"]
    db.expire_all()
    assert db.get(QuestionPost, pid).shadow_for == [secret.id]
    qapi.delete_user_data(db, secret.id); db.commit()
    db.expire_all()
    assert secret.id not in (db.get(QuestionPost, pid).shadow_for or [])


def test_staff_view_never_says_who_blocked_whom(client, db, make_user):
    """Review L8: least data for moderators."""
    secret, blocked, mod = make_user("Secret"), make_user("Blocked"), make_user("Mod")
    q = ask(client, secret, title="How do labs share kelp tank data safely?", anonymous=True)
    mod_service.block(db, secret.id, blocked.id); db.commit()
    pid = answer(client, blocked, q["id"], body="Use a data trust agreement")["post_id"]
    r = client.get(f"{BASE}/staff/post/{pid}", headers=auth(mod, "moderator"))
    assert r.status_code == 200 and "shadow_for" not in r.json() and secret.id not in r.text

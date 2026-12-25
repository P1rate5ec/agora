"""Writing again on a thread where you are anonymous keeps you anonymous unless you choose your name."""
from agora.modules.questions.models import QuestionPost
from tests.conftest import auth


def _ask(client, user, anonymous=True) -> str:
    r = client.post("/v1/questions", headers=auth(user), json={
        "title": "Why does my result not replicate?", "anonymous": anonymous})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _write(client, user, qid, **extra) -> dict:
    r = client.post(f"/v1/questions/{qid}/posts", headers=auth(user), json={"body": "thanks, tried that", **extra})
    assert r.status_code == 201, r.text
    return r.json()


def _get(client, user, qid) -> dict:
    return client.get(f"/v1/questions/{qid}", headers=auth(user)).json()


def _anon(db, post_id) -> bool:
    db.expire_all()
    return db.get(QuestionPost, post_id).anonymous


def test_the_anonymous_asker_stays_anonymous_when_the_request_does_not_say(client, db, make_user):
    asker, other = make_user("Asker"), make_user("Other")
    qid = _ask(client, asker)
    answer = _write(client, other, qid)["post_id"]
    assert not _anon(db, answer)  # nobody else's default changes
    reply = _write(client, asker, qid, parent_id=answer)["post_id"]
    assert _anon(db, reply)
    assert _anon(db, _write(client, asker, qid)["post_id"])  # an answer to their own question too
    shown = _get(client, other, qid)
    assert asker.id not in str(shown) and "Asker" not in str(shown)


def test_the_member_may_still_choose_their_name(client, db, make_user):
    asker = make_user("Asker")
    qid = _ask(client, asker)
    assert not _anon(db, _write(client, asker, qid, anonymous=False)["post_id"])


def test_someone_who_already_replied_anonymously_stays_anonymous(client, db, make_user):
    asker, other = make_user("Asker"), make_user("Other")
    qid = _ask(client, asker, anonymous=False)
    assert not _anon(db, _write(client, asker, qid)["post_id"])
    _write(client, other, qid, anonymous=True)
    assert _anon(db, _write(client, other, qid)["post_id"])


def test_the_thread_says_how_a_new_post_would_go_out(client, make_user):
    asker, other = make_user("Asker"), make_user("Other")
    qid = _ask(client, asker)
    assert _get(client, asker, qid)["reply_anonymous"] == "asker"
    assert _get(client, other, qid)["reply_anonymous"] is None
    _write(client, other, qid, anonymous=True)
    assert _get(client, other, qid)["reply_anonymous"] == "replied"
    named = _ask(client, asker, anonymous=False)
    assert _get(client, asker, named)["reply_anonymous"] is None


def test_already_asked_matches_other_word_endings(client, make_user):
    asker = make_user("Asker")
    r = client.post("/v1/questions", headers=auth(asker), json={"title": "Why are my results not replicating in studies?"})
    qid = r.json()["id"]
    got = client.get("/v1/questions/similar", headers=auth(asker), params={"title": "result replicated in a study"}).json()
    assert [i["id"] for i in got["items"]] == [qid]

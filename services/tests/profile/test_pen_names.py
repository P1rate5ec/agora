"""Pen names in any script; no look-alikes, invisible characters or copies of another pen name."""
import pytest

from agora.modules.profile.models import Persona
from tests.conftest import auth


def _put(client, user, name):
    return client.put("/v1/profile/persona", headers=auth(user), json={"pen_name": name})


@pytest.mark.parametrize("name", ["Тихая Цапля", "静かな鷺", "小明", "조용한 왜가리", "शांत बगुला", "นกกระสา", "مالك الحزين",
                                  "Héron Discret", "Li 李", "AI研究者", "Ω-lab", "Quiet_Heron.2"])
def test_any_script(client, make_user, name):
    r = _put(client, make_user(), name)
    assert r.status_code == 200, r.text
    assert r.json()["pen_name"] == name


@pytest.mark.parametrize("name", ["Jоhn", "Heron\u200b", "He\u202eron", "He\u00adron", "a\u3164b", "a\u034fbc", " Heron",
                                  "a\u0301\u0301\u0301\u0301\u0301\u0301bc", "He\nron", "\u0301Heron", "Heron👍", "ab",
                                  "x" * 61])
def test_refused(client, make_user, name):
    assert _put(client, make_user(), name).status_code in (400, 422)


@pytest.mark.parametrize(("first", "second"), [
    ("Quiet Heron", "quiet_heron"), ("Quiet Heron", "QuietHeron"), ("Quiet Heron", "Quíet Héron"),
    ("Quiet Heron", "Quiet Her0n"), ("coco", "сосо"), ("Тихая Цапля", "тихая-цапля"), ("Quiet Heron", "Ｑｕｉｅｔ Heron"),
])
def test_cannot_copy_another_pen_name(client, make_user, first, second):
    a, b = make_user(), make_user()
    assert _put(client, a, first).status_code == 200
    assert _put(client, b, second).status_code == 409


def test_own_name_in_another_spelling_is_refused(client, make_user):
    assert _put(client, make_user("José García"), "jose_garcia").status_code == 400


def test_existing_names_stay_valid(client, db, make_user):
    a, b = make_user(), make_user()
    for user, name in ((a, "Quiet Heron"), (b, "Quiet_Heron ")):  # stored before the comparison existed
        db.add(Persona(user_id=user.id, pen_name=name))
    db.commit()
    for user, name in ((a, "Quiet Heron"), (b, "Quiet_Heron ")):
        r = client.put("/v1/profile/persona", headers=auth(user), json={"pen_name": name, "enabled": False})
        assert r.status_code == 200, r.text
        assert r.json()["pen_name"] == name

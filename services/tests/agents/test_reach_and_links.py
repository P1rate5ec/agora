"""What the model writes cannot link out, a block ends a shared room, and a comparison is announced once a day."""
from __future__ import annotations

import pytest

from agora.modules.agents import prompting
from agora.modules.notifications.models import NotificationItem
from tests.agents.test_prescreens import _pair
from tests.agents.test_rooms import _create, trio  # noqa: F401 - fixture
from tests.conftest import auth


@pytest.mark.parametrize("url", ["https://evil.example#.doi.org/x", "https://evil.example\\.doi.org/x", "https://evil.example%2f.doi.org/",
                                 "https://evil.example@doi.org/x", "https://evil.example\uff0f.doi.org/", "https://doi.org:8443/x",
                                 "https://doi.org.evil.example/x", "//evil.example#.arxiv.org", "www.evil.example#.doi.org"])
def test_a_look_alike_scholarly_link_is_removed(url):
    assert "evil" not in prompting.safe_output(f"see {url} now") and "8443" not in prompting.safe_output(f"see {url} now")


def test_real_scholarly_links_stay():
    for url in ("https://doi.org/10.1000/abc", "https://www.arxiv.org/abs/1234.5678?x=1", "https://en.wikipedia.org/wiki/Maize"):
        assert url in prompting.safe_output(f"see {url} now")


def test_a_block_after_joining_silences_the_agent(client, db, trio, fake_llm):  # noqa: F811
    a, b, _c = trio
    gid = _create(client, a, b)["group_id"]
    assert client.post(f"/v1/agents/rooms/{gid}/accept", headers=auth(b)).status_code == 200
    assert client.get(f"/v1/agents/rooms/{gid}", headers=auth(a)).json()["can_run"]
    assert client.post(f"/v1/moderation/blocks/{a.id}", headers=auth(b)).status_code == 201
    before = len(fake_llm.calls)
    assert client.post(f"/v1/agents/rooms/{gid}/run", json={}, headers=auth(a)).status_code == 409
    assert len(fake_llm.calls) == before


def test_repeated_comparisons_tell_the_other_person_once_a_day(client, db, make_user):
    a, b = _pair(db, make_user)
    for _ in range(3):
        assert client.post("/v1/agents/prescreen", json={"other_user_id": b.id}, headers=auth(a)).status_code == 200
    db.expire_all()
    told = {u.id: db.query(NotificationItem).filter_by(user_id=u.id, kind="agents.prescreen").count() for u in (a, b)}
    assert told == {a.id: 3, b.id: 1}
    assert len(client.get("/v1/agents/prescreens", headers=auth(b)).json()) == 3  # nothing is hidden: the list has them all

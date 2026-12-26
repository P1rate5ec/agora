"""Postgres races of the story features: a private item withdrawn while the story that quotes it is being published
must never stay on the feed, and one member's report is written once however many tabs ask for it."""
from __future__ import annotations

import json
import os
import threading
import time

import pytest

from agora.core import bridge, groups
from agora.core import db as core_db
from agora.modules.feed import deadends
from agora.modules.makingof import privacy, service
from agora.modules.makingof.models import MakingofStory
from agora.modules.rosetta import search
from agora.modules.rosetta import service as rosetta

pytestmark = pytest.mark.skipif(not os.environ.get("AGORA_TEST_DATABASE_URL", "").startswith("postgresql"),
                                reason="needs Postgres")


def _in_thread(work, out: list) -> threading.Thread:
    def run() -> None:
        s = core_db.session_factory()()
        try:
            res = work(s)
            s.commit()
        except Exception as exc:  # noqa: BLE001 - collected and asserted on
            s.rollback()
            res = exc
        finally:
            s.close()
        out.append(res)

    t = threading.Thread(target=run)
    t.start()
    return t


def test_withdrawing_an_item_while_the_story_is_published_takes_it_down(db, make_user, social, monkeypatch):
    ada = make_user("Ada Lovett")
    g = groups.create_group(db, "Tide Lab", ada.id)
    end = deadends.create(db, ada.id, "Private failure", "x", [], "private")
    privacy.opt_in(db, ada.id, g.id, "deadend", end.id)
    st = service.create(db, ada.id, g.id)
    service.approve(db, st.id, ada.id, service.version(st))
    sid, seen = st.id, service.version(st)
    db.commit()

    posting, go = threading.Event(), threading.Event()
    real = bridge.FakeSocialBridge.post_status

    def slow(self, *a, **k):
        posting.set()
        go.wait(5)
        return real(self, *a, **k)

    monkeypatch.setattr(bridge.FakeSocialBridge, "post_status", slow)
    published, withdrawn = [], []
    a = _in_thread(lambda s: service.publish(s, sid, ada.id, seen).status, published)
    assert posting.wait(5)  # the story is approved and on its way to the feed
    b = _in_thread(lambda s: privacy.opt_out(s, ada.id, g.id, "deadend", end.id), withdrawn)
    time.sleep(0.5)  # the withdrawal has read the story by now, or waits for it
    go.set()
    a.join()
    b.join()
    assert published == ["published"] and withdrawn == [1]
    db.expire_all()
    st = db.get(MakingofStory, sid)
    assert st.status == "retracted" and social.statuses == []
    assert "Private failure" not in json.dumps([st.timeline, st.claims])


def test_one_report_for_many_tabs(db, make_user, fake_llm, monkeypatch):
    from agora.modules.agents import runtime
    from agora.modules.profile.models import Profile

    me = make_user("Epi")
    runtime.get_settings_row(db, me.id).ai_opt_in = True
    db.add(Profile(user_id=me.id, display_name="Epi", bio="I model outbreaks"))
    rosetta.set_search_consent(db, me.id, True)
    db.commit()
    fake_llm.responder = lambda s, m: (time.sleep(0.2), "{}")[1]
    search.set_client(search.FakeSearch([]))
    out: list = []
    try:
        for t in [_in_thread(lambda s: rosetta.generate(s, me.id, commit=s.commit).state, out) for _ in range(5)]:
            t.join()
    finally:
        search.set_client(None)
    assert out.count("no_matches") == 1, out
    assert all(getattr(r, "status_code", None) == 409 for r in out if r != "no_matches"), out

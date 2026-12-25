"""Every built-in bot from the chat message to the posted answer, and with the modules it uses switched off."""
import re
from datetime import UTC, datetime, timedelta

import pytest

from agora.core import groups as core
from agora.core.release_gate import FeatureUnavailable
from agora.modules.bots import service
from agora.modules.bots.models import BotInstall, SkillSwap
from agora.modules.integrations import clients_more
from tests.bots.helpers import dm_texts, install, posts, register, say
from tests.conftest import auth

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


def tick(db, now):
    n = service.run_due_ticks(db, now)
    db.commit()
    return n


@pytest.fixture
def arxiv():
    fake = clients_more.FakeClient()
    clients_more.set_client("arxiv", fake)
    yield fake
    clients_more.reset_clients()


def paper(n, title=None):
    return {"title": title or f"Paper {n}", "abstract": "An abstract", "authors": ["A"], "year": 2026, "doi": None,
            "arxiv_id": f"2612.{n:05d}", "url": f"http://arxiv.org/abs/2612.{n:05d}v1", "published": NOW.isoformat()}


def off(name):
    def gone(*_a, **_k):
        raise FeatureUnavailable(name)
    return gone


def _profile(client, user, **fields):
    r = client.patch("/v1/profile/me", json=fields, headers=auth(user))
    assert r.status_code == 200, r.text


# ---- matcher ----------------------------------------------------------------------------------------------------
def test_match_end_to_end_is_private_and_uses_only_public_fields(client, db, w, chat, make_user):
    for name, vis in (("Open Olga", "public"), ("Hidden Hans", "private")):
        u = make_user(name, age_checked=True)
        _profile(client, u, display_name=name, bio="I study coral reefs", topics=["coral reefs"], methods=["diving surveys"],
                 visibility={"bio": vis, "topics": vis, "methods": vis, "fields": vis})
    db.commit()
    install(client, w, builtin_key="matcher")
    say(db, w, w.b, "/match coral reefs diving surveys")
    assert posts(chat, w) == []
    answer = dm_texts(chat, w.b)[-1]
    assert "Open Olga" in answer and "Hidden Hans" not in answer
    assert dm_texts(chat, w.a) == []


def test_match_says_so_when_there_is_nobody_or_matching_is_off(client, db, w, chat, monkeypatch):
    install(client, w, builtin_key="matcher")
    say(db, w, w.b, "/match underwater basket weaving")
    assert "No suggestions for Stats club yet" in dm_texts(chat, w.b)[-1]
    monkeypatch.setattr("agora.modules.matching.api.search_people", off("matching"))
    say(db, w, w.b, "/match")
    assert "not available right now" in dm_texts(chat, w.b)[-1] and posts(chat, w) == []


def test_match_leaves_out_people_the_asker_blocked(client, db, w, chat, monkeypatch, make_user):
    x = make_user("Xavier")
    monkeypatch.setattr("agora.modules.matching.api.search_people",
                        lambda *a, exclude_user_ids=(), **k: [{"user_id": x.id, "why": "y"}] if x.id not in exclude_user_ids else [])
    install(client, w, builtin_key="matcher")
    say(db, w, w.b, "/match")
    assert "Xavier" in dm_texts(chat, w.b)[-1]
    from agora.modules.moderation import service as moderation
    moderation.block(db, w.b.id, x.id)
    db.commit()
    say(db, w, w.b, "/match")
    assert "Xavier" not in dm_texts(chat, w.b)[-1]


# ---- papers -----------------------------------------------------------------------------------------------------
def test_arxiv_watcher_end_to_end(client, db, w, chat, arxiv):
    d = install(client, w, builtin_key="arxiv_watcher", config={"topic": "papers"})
    say(db, w, w.b, "/arxiv")
    assert "nothing yet" in posts(chat, w)[-1]
    say(db, w, w.b, "/arxiv add causal inference")
    say(db, w, w.b, "/arxiv add cat:stat.ML")
    say(db, w, w.b, "/arxiv add cat:not a category")
    assert "cat:cs.LG" in posts(chat, w)[-1]
    seen = client.get(f"/v1/bots/groups/{w.g.id}", headers=auth(w.b)).json()[0]
    assert seen["config"]["watch"] == ["causal inference", "cat:stat.ML"]  # the settings form shows the same list
    arxiv.new = [paper(i) for i in range(7)]
    assert tick(db, NOW) == 1
    assert {q for kind, q in arxiv.calls if kind == "search_new"} == {"stat.ML", "causal inference"}
    last = chat.messages[w.g.zulip_channel_id][-1]
    assert last["topic"] == "papers" and "Paper 0" in last["content"] and "and 2 more" in last["content"]
    assert "https://arxiv.org/abs/2612.00000v1" in last["content"]
    assert tick(db, NOW + timedelta(hours=7)) == 0  # nothing new
    from agora.modules.bots.builtin import papers
    papers.reset_cache()
    arxiv.new = [paper(9, "Late listing @**all**"), *arxiv.new]  # submitted days ago, listed by arXiv only now
    assert tick(db, NOW + timedelta(days=2)) == 1
    assert "Late listing @\u200b" in posts(chat, w)[-1] or "Late listing @all" in posts(chat, w)[-1]
    say(db, w, w.a, "/arxiv remove Causal Inference")
    assert posts(chat, w)[-1] == "Removed. Watching: cat:stat.ML"
    say(db, w, w.a, "/arxiv remove nothing")
    assert "does not watch" in posts(chat, w)[-1]
    assert d["bot"]["settings_schema"][0]["key"] == "watch"


def test_paper_of_the_day_uses_public_topics_and_keeps_its_rhythm(client, db, w, chat, arxiv):
    _profile(client, w.a, topics=["Bayesian statistics"], visibility={"topics": "public"})
    _profile(client, w.b, topics=["secret project"], visibility={"topics": "private"})
    install(client, w, builtin_key="paper_of_the_day")
    db.commit()
    arxiv.new = [paper(i) for i in range(5)]
    say(db, w, w.b, "/paper")
    assert "Paper of the day" in posts(chat, w)[-1] and "Paper 0" in posts(chat, w)[-1]
    asked = [q for kind, q in arxiv.calls if kind == "search_new"]
    assert asked and all("secret" not in q for q in asked)
    assert tick(db, NOW) == 1
    assert tick(db, NOW + timedelta(hours=23)) == 0
    assert tick(db, NOW + timedelta(hours=24, minutes=4)) == 1
    assert tick(db, NOW + timedelta(hours=48, minutes=1)) == 1  # due at the same time of day, no drift


def test_paper_bots_when_papers_or_profiles_are_off(client, db, w, chat, monkeypatch):
    install(client, w, builtin_key="paper_of_the_day")
    install(client, w, builtin_key="arxiv_watcher", config={"watch": ["priors"]})
    say(db, w, w.b, "/paper")
    assert "do not know this group's topics" in posts(chat, w)[-1]
    monkeypatch.setattr("agora.modules.profile.api.visible_profile", off("profile"))
    say(db, w, w.b, "/paper")
    assert "do not know this group's topics" in posts(chat, w)[-1]
    client.patch(f"/v1/bots/groups/{w.g.id}/{_id(client, w, 'paperoftheday')}", json={"config": {"topics": ["priors"]}}, headers=auth(w.a))
    monkeypatch.setattr("agora.modules.integrations.api.new_arxiv_papers", off("integrations"))
    db.commit()
    say(db, w, w.b, "/paper")
    assert "No new paper found for priors" in posts(chat, w)[-1]
    assert tick(db, NOW) == 0


def _id(client, w, handle):
    return next(b["id"] for b in client.get(f"/v1/bots/groups/{w.g.id}", headers=auth(w.a)).json() if b["handle"] == handle)


# ---- reading group ----------------------------------------------------------------------------------------------
def test_reading_group_whole_story(client, db, w, chat):
    install(client, w, builtin_key="reading_group", config={"topic": "club"})
    say(db, w, w.b, "/rg confirm")
    assert "No reading group is planned" in posts(chat, w)[-1]
    say(db, w, w.b, "/rg propose @**all** Priors")
    assert "@\u200b**all**" in posts(chat, w)[-1] and "do not show a time zone" in posts(chat, w)[-1]
    for bad in ("0", "9", "two", "-1", "²"):
        say(db, w, w.a, f"/rg vote {bad}")
        assert "from 1 to 3" in posts(chat, w)[-1]
    say(db, w, w.a, "/rg vote 3")
    say(db, w, w.b, "/rg vote 3")
    assert "(2 votes)" in posts(chat, w)[-1]
    say(db, w, w.b, "/rg confirm")
    confirmed = posts(chat, w)[-1]
    assert confirmed.startswith("Confirmed") and "/meet/readinggroup/" in confirmed
    say(db, w, w.a, "/rg propose Something else")
    assert "already set" in posts(chat, w)[-1]
    poll = db.query(BotInstall).one().state["poll"]
    when = datetime.fromisoformat(poll["when"])
    assert when == datetime.fromisoformat(poll["options"][2])
    assert tick(db, when - timedelta(hours=2)) == 0
    assert tick(db, when - timedelta(minutes=30)) == 1 and tick(db, when - timedelta(minutes=20)) == 0
    assert chat.messages[w.g.zulip_channel_id][-1]["topic"] == "club"
    say(db, w, w.a, "/rg cancel")
    assert "Session cancelled" in posts(chat, w)[-1]
    say(db, w, w.a, "/rg propose Something else")
    assert "Something else" in posts(chat, w)[-1]


def test_reading_group_never_uses_a_hidden_time_zone(client, db, w, chat):
    from agora.modules.bots.builtin.reading import member_zones

    _profile(client, w.a, timezone="Europe/Berlin", visibility={"timezone": "public"})
    _profile(client, w.b, timezone="Asia/Tokyo", visibility={"timezone": "private"})
    zones = member_zones(db, w.g.id)
    assert str(zones[w.a.id]) == "Europe/Berlin" and zones[w.b.id] is None


def test_reading_group_with_profiles_off(client, db, w, chat, monkeypatch):
    monkeypatch.setattr("agora.modules.profile.api.visible_profile", off("profile"))
    install(client, w, builtin_key="reading_group")
    say(db, w, w.b, "/rg propose Priors")
    assert "1." in posts(chat, w)[-1]


# ---- skill swap -------------------------------------------------------------------------------------------------
def test_skill_swap_whole_story(client, db, w, chat, monkeypatch):
    install(client, w, builtin_key="skill_swap")
    say(db, w, w.b, "/swap offer Python")
    say(db, w, w.a, "/swap want python")
    say(db, w, w.a, "/swap remove cooking")
    assert "do not list cooking" in posts(chat, w)[-1]
    import agora.modules.moderation.api as mod
    with monkeypatch.context() as m:
        m.setattr(mod, "is_blocked", lambda _db, x, y: x != y)
        say(db, w, w.a, "/swap match")
        assert "No new pairs" in posts(chat, w)[-1]  # never pairs two people who blocked each other
    say(db, w, w.a, "/swap match")
    ref = re.search(r"- (\w{6}): Bo teaches python to Ada", posts(chat, w)[-1]).group(1)
    say(db, w, w.a, f"/swap schedule {ref} soon")
    assert "YYYY-MM-DD" in posts(chat, w)[-1]
    say(db, w, w.a, f"/swap schedule {ref} 2020-01-01 10:00")
    assert "in the past" in posts(chat, w)[-1]
    t = (datetime.now(UTC) + timedelta(days=2)).replace(second=0, microsecond=0)
    say(db, w, w.a, f"/swap schedule {ref} {t:%Y-%m-%d %H:%M}")
    assert f"/meet/skillswap/{db.query(SkillSwap).one().id}" in posts(chat, w)[-1]
    assert tick(db, t - timedelta(minutes=30)) == 1 and "Teach-back reminder" in posts(chat, w)[-1]
    say(db, w, w.b, f"/swap done {ref}")
    assert "Only the learner" in posts(chat, w)[-1]
    say(db, w, w.a, f"/swap done {ref}")
    say(db, w, w.b, "/swap rep")
    assert "Bo: 1 completed" in posts(chat, w)[-1]
    say(db, w, w.a, "/swap done zzzzzz")
    assert "Lesson not found" in posts(chat, w)[-1]


# ---- all of them ------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("key", sorted(service.BUILTINS))
def test_builtin_works_in_a_humans_only_group_and_in_every_form(client, db, w, chat, arxiv, key):
    """Built-in bots use no AI and send nobody's messages anywhere, so they also work in humans-only groups."""
    core.get_group(db, w.g.id).ai_policy = "humans_only"
    db.commit()
    install(client, w, builtin_key=key)
    impl = service.BUILTINS[key]
    for text in (f"/{impl.commands[0]}", f"@{impl.handle}", f"@**{impl.name}** /{impl.commands[0]}"):
        n = len(posts(chat, w)) + len(dm_texts(chat, w.b))
        say(db, w, w.b, text)
        assert len(posts(chat, w)) + len(dm_texts(chat, w.b)) > n, text


@pytest.mark.parametrize("key", sorted(service.BUILTINS))
def test_a_crashing_command_answers_in_plain_words(client, db, w, chat, monkeypatch, key):
    def boom(*_a, **_k):
        raise RuntimeError("inner detail")

    install(client, w, builtin_key=key)
    monkeypatch.setattr(type(service.BUILTINS[key]), "handle_command", boom)
    say(db, w, w.b, f"/{service.BUILTINS[key].commands[0]}")
    assert posts(chat, w) == ["That did not work just now. Please try again in a few minutes."]


def test_one_failing_group_does_not_stop_the_others_and_is_tried_again(client, db, w, chat, arxiv, monkeypatch):
    install(client, w, builtin_key="arxiv_watcher", config={"watch": ["a topic"]})
    g2 = core.create_group(db, "Second", w.a.id, [], ai_policy="post")
    db.commit()
    db.refresh(g2)
    service.install(db, g2.id, w.a.id, None, "arxiv_watcher", {"watch": ["b topic"]})
    db.commit()
    arxiv.new = [paper(1)]
    bot = type(service.BUILTINS["arxiv_watcher"])
    real = bot.tick_install
    monkeypatch.setattr(bot, "tick_install", lambda self, db_, inst, now: 1 / 0 if inst.group_id == w.g.id else real(self, db_, inst, now))
    assert tick(db, NOW) == 1 and "Paper 1" in chat.messages[g2.zulip_channel_id][-1]["content"]
    monkeypatch.setattr(bot, "tick_install", real)
    assert tick(db, NOW + timedelta(minutes=10)) == 0
    assert tick(db, NOW + timedelta(minutes=35)) == 1  # not a whole interval later


def test_a_rolled_back_tick_posts_nothing_and_runs_again(client, db, w, chat, arxiv):
    install(client, w, builtin_key="arxiv_watcher", config={"watch": ["a topic"]})
    db.commit()
    arxiv.new = [paper(1)]
    assert service.run_due_ticks(db, NOW) == 1
    db.rollback()
    assert posts(chat, w) == []
    db.expire_all()
    assert tick(db, NOW) == 1 and len(posts(chat, w)) == 1
    assert tick(db, NOW) == 0


def test_archived_group_is_quiet(client, db, w, chat, arxiv):
    install(client, w, builtin_key="arxiv_watcher", config={"watch": ["a topic"]})
    core.get_group(db, w.g.id).status = "archived"
    db.commit()
    arxiv.new = [paper(1)]
    assert tick(db, NOW) == 0
    say(db, w, w.b, "/arxiv list")
    assert posts(chat, w) == []


def test_command_flood_is_limited(client, db, w, chat):
    install(client, w, builtin_key="skill_swap")
    for _ in range(25):
        say(db, w, w.b, "/swap rep")
    assert len(posts(chat, w)) == 20
    say(db, w, w.a, "/swap rep")
    assert len(posts(chat, w)) == 21


def test_third_party_bot_stays_silent_when_the_text_filter_is_off(client, db, w, chat, server, monkeypatch):
    bot = register(client, w.a)
    install(client, w, bot["id"])
    monkeypatch.setattr("agora.modules.moderation.api.check_text", off("moderation"))
    db.commit()
    say(db, w, w.b, "@helper hi")
    assert len(server.sent) == 1 and posts(chat, w) == []

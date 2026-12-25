"""Changed server secret, groups that vanish, polite and honest fetching, the comparison at scale."""
import itertools
import random
import time

import httpx
import pytest
from cryptography.fernet import Fernet

from agora.core.config import get_settings
from agora.core.ids import utcnow
from agora.modules.raceradar import api, scoring, source, watch
from agora.modules.raceradar.models import RadarCursor, RadarKey, RadarOverlap
from tests.conftest import auth
from tests.raceradar.test_raceradar import SAME_IDEA, _get, _group, _later, _paper, _register


@pytest.fixture(autouse=True)
def fake():
    f = source.FakeSource()
    source.set_source(f)
    yield f
    source.set_source(None)


def _secret(monkeypatch, value):
    monkeypatch.setenv("AGORA_SECRETS_KEY", value)
    get_settings.cache_clear()


def test_a_changed_secret_asks_for_the_drafts_again_and_never_fails(client, db, make_user, monkeypatch, fake):
    first, second = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    _secret(monkeypatch, first)
    a, _, ga = _group(db, make_user, "A")
    b, _, gb = _group(db, make_user, "B")
    old = _register(client, a, ga, blind=True).json()
    _register(client, b, gb, SAME_IDEA, blind=True)
    assert old["needs_adding_again"] is False
    fake.papers["cs.LG"] = [_paper(SAME_IDEA)]
    api.run_preprint_watch(db)
    db.commit()
    _later(db)

    _secret(monkeypatch, second)
    row = _get(client, f"/groups/{ga}/fingerprints", a).json()[0]
    assert row["needs_adding_again"] and row["label"] == ""
    alert = _get(client, f"/groups/{ga}/alerts", a).json()["alerts"][0]
    assert alert["unreadable"] and alert["paper"]["url"] is None and alert["why"] == []
    assert _get(client, f"/groups/{ga}/overlaps", a).status_code == 200
    r = client.post(f"/v1/raceradar/alerts/{alert['id']}/dismiss", json={"dismissed": True}, headers=auth(a))
    assert r.status_code == 200
    assert api.export_user_data(db, a.id)["drafts_added"]
    assert api.run_daily(db)["preprint"]["alerts"] == 0  # old tags are not compared with new ones
    db.commit()
    assert client.delete(f"/v1/raceradar/fingerprints/{old['id']}", headers=auth(a)).status_code == 200
    r = _register(client, a, ga)
    assert r.status_code == 200 and r.json()["needs_adding_again"] is False
    assert api.run_preprint_watch(db)["alerts"] == 1 and db.query(RadarKey).count() == 2
    db.commit()

    _secret(monkeypatch, first)  # the old secret is put back: the drafts from then work again
    assert [f["needs_adding_again"] for f in _get(client, f"/groups/{gb}/fingerprints", b).json()] == [False]
    assert _get(client, f"/groups/{ga}/fingerprints", a).json()[0]["needs_adding_again"]


@pytest.mark.parametrize("answered", [False, True])
def test_a_match_does_not_vanish_with_the_other_group(client, db, make_user, answered):
    a, _, ga = _group(db, make_user, "A")
    b, _, gb = _group(db, make_user, "B")
    _register(client, a, ga, blind=True)
    _register(client, b, gb, SAME_IDEA, blind=True)
    assert _later(db)["overlaps"] == 1
    before = _get(client, f"/groups/{ga}/overlaps", a).json()
    if answered:
        client.post(f"/v1/raceradar/groups/{gb}/overlaps/{before[0]['id']}/consent", json={"agree": True},
                    headers=auth(b))
    watch.purge_group(db, gb)
    db.commit()
    assert _get(client, f"/groups/{ga}/overlaps", a).json() == before
    ov = db.query(RadarOverlap).one()
    assert gb not in (ov.group_a, ov.group_b) and not ov.consent_a_by and not ov.consent_b_by
    r = client.post(f"/v1/raceradar/groups/{ga}/overlaps/{ov.id}/consent", json={"agree": True}, headers=auth(a))
    assert r.status_code == 200 and r.json()["status"] == "pending"
    watch.purge_group(db, ga)
    assert db.query(RadarOverlap).count() == 0


def _feed(n):
    e = f"<entry><id>http://arxiv.org/abs/1.1</id><published>{utcnow().isoformat()}</published><title>t</title></entry>"
    return f'<feed xmlns="http://www.w3.org/2005/Atom">{e * n}</feed>'


def test_a_pause_between_all_requests_and_a_note_when_papers_were_left_out(client, db, make_user, monkeypatch):
    waits, size = [], {"n": 0}
    src = source.ArxivSource(httpx.MockTransport(lambda r: httpx.Response(200, text=_feed(size["n"]))), waits.append)
    since = utcnow().replace(year=2020)
    for c in ("cs.LG", "cs.AI", "cs.CV"):
        assert src.fetch(c, since) == []
    assert waits == [source.PAUSE_SECONDS] * 2
    monkeypatch.setattr(source, "MAX_PAGES", 2)
    size["n"] = source.PAGE
    admin, _, gid = _group(db, make_user)
    _register(client, admin, gid)
    source.set_source(src)
    out = api.run_preprint_watch(db)
    db.commit()
    assert out["cut_short"] == ["cs.LG"] and out["checked"] == 2 * source.PAGE
    assert db.query(RadarCursor).one().cut_short and api.stats(db)["areas_cut_short"] == 1
    size["n"] = 3
    assert api.run_preprint_watch(db)["cut_short"] == [] and api.stats(db)["areas_cut_short"] == 0


def test_stats_say_whether_preprints_are_real(db):
    assert api.stats(db)["preprints_live"] is False


def _drafts(n, size, vocab, seed=3):
    rnd = random.Random(seed)
    out = []
    for _ in range(n):
        words = [f"w{min(int(rnd.expovariate(3 / vocab)), vocab)}" for _ in range(size)]
        out.append((set(words), {a + b for a, b in itertools.pairwise(words)}))
    return out


def test_fast_comparison_agrees_with_the_plain_one():
    for size, vocab in ((40, 60), (60, 200), (30, 30)):
        d = [*_drafts(60, size, vocab), (set("abc"), set()), (set(), set())]
        fast = {(i, j) for i, near in scoring.close_pairs(d) for j in near}
        plain = {(i, j) for i in range(len(d)) for j in range(i + 1, len(d))
                 if scoring.close(*d[i], *d[j], scoring.OVERLAP_THRESHOLD, scoring.OVERLAP_MIN_SHARED)}
        assert fast == plain


def test_two_thousand_drafts_compare_in_seconds():
    d = _drafts(2000, 200, 4000)
    start = time.monotonic()
    list(scoring.close_pairs(d))
    assert time.monotonic() - start < 15



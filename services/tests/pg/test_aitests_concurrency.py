"""House Exam and Field Verdict under two requests at once. Needs Postgres (row locks); skipped otherwise."""
from __future__ import annotations

import os

import pytest
from sqlalchemy import func, select

from agora.core.groups import create_group
from agora.modules.fieldverdict import service as fv
from agora.modules.fieldverdict import voting
from agora.modules.fieldverdict.models import FVModel, Matchup
from agora.modules.houseexam import api, items, results, runs, service
from agora.modules.houseexam.models import Exam, ExamItem, ExamRun
from agora.modules.houseexam.runners import FakeRunner

from .test_questions_bans_concurrency import _race

pytestmark = pytest.mark.skipif(not os.environ.get("AGORA_TEST_DATABASE_URL", "").startswith("postgresql"), reason="needs Postgres")
FIELD = "ecology"


@pytest.fixture
def pair(db, make_user, monkeypatch):
    owner, judge = make_user("Owner"), make_user("Judge")
    monkeypatch.setattr(fv, "verified_fields", lambda _db, _uid: {FIELD})
    for name in ("One", "Two", "Three"):
        db.add(FVModel(label=name, vendor=f"{name} Co", vendor_domains=[], provider="fake", zero_retention=True))
    db.flush()
    for n in range(3):
        q = fv.contribute(db, owner.id, FIELD, f"Question {n}?")
        for m in db.scalars(select(FVModel)):
            fv.store_answer(db, q.id, m.id, f"{m.label} says")
    db.commit()
    return judge


def test_two_tabs_get_the_same_match_up(db, pair):
    out = _race([lambda s: voting.next_matchup(s, pair.id, FIELD)["matchup_id"]] * 6)
    assert len(set(map(str, out))) == 1, out
    assert db.scalar(select(func.count(Matchup.id))) == 1


def test_a_double_click_is_one_vote(db, pair):
    mid = voting.next_matchup(db, pair.id, FIELD)["matchup_id"]
    db.commit()
    out = _race([lambda s, c=c: voting.vote(s, pair.id, mid, c).choice for c in ("A", "B", "A", "B")])
    assert sum(isinstance(o, str) for o in out) == 1, out


@pytest.fixture
def exam(db, make_user):
    a = make_user("Admin")
    g = create_group(db, "Lab", a.id, [], ai_policy="read")
    x = service.create_exam(db, g.id, a.id, "Exam", ["fake", "group_server"])
    for n in range(3):
        it = items.add_item(db, x, a.id, {"question": f"q{n}", "reference": "1", "kind": "exact"})
        items.review_item(db, x, it.id, a.id, True)
    db.commit()
    return x.id, a.id


def test_one_download_takes_one_upload(db, exam):
    eid, uid = exam
    b = results.export_for_runner(db, db.get(Exam, eid), uid)
    db.commit()
    rows = [{"item_id": i["id"], "score": 1.0, "graded_by": "exact"} for i in b["items"]]
    out = _race([lambda s: results.ingest_runner_results(s, s.get(Exam, eid), uid, bundle_id=b["bundle_id"], digest=b["digest"],
                                                         model_label="m", results=rows).id] * 4)
    assert sum(isinstance(o, str) for o in out) == 1, out


def test_one_draft_is_reviewed_once(db, exam):
    eid, uid = exam
    it = items.add_item(db, db.get(Exam, eid), uid, {"question": "q", "reference": "1", "kind": "exact"}).id
    db.commit()
    out = _race([lambda s, edits=e: items.review_item(s, s.get(Exam, eid), it, uid, True, edits).id
                 for e in (None, {"question": "better"}, None)])
    assert sum(isinstance(o, str) for o in out) == 1, out
    assert db.scalar(select(func.count(ExamItem.id)).where(ExamItem.status == "approved")) == 4


def test_two_workers_never_ask_a_question_twice(db, exam):
    class Slow(FakeRunner):
        instant = False

    eid, uid = exam
    seen = Slow(default="1")
    service.set_runner_override("fake", seen)
    try:
        rid = runs.run_exam(db, db.get(Exam, eid), uid, "fake", ["fake"], "m", False).id
        db.commit()
        for _ in range(4):
            _race([api.run_due] * 3)
    finally:
        service.set_runner_override("fake", None)
    db.expire_all()
    run = db.get(ExamRun, rid)
    assert run.status == "done" and run.score == 1.0 and len(run.results) == 3
    assert len(seen.seen) == 3, "each question goes to the model once"

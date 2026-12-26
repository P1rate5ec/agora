"""What was promised to be erased is erased even after the feature was switched off: Forgetful Referee's secrets and
keys, Traveling Analysis's code and unreleased rows, and Score's unsigned sheet when its sealed room is wiped."""
from __future__ import annotations

from datetime import timedelta

import pytest

from agora.core import events, release
from agora.core.crypto import KeyServiceError, get_key_service
from agora.core.groups import create_group
from agora.core.ids import utcnow
from agora.jobs import all_jobs
from agora.modules.referee import keys
from agora.modules.referee.models import RefereeSecret, RefereeSession
from agora.modules.score.models import ScoreProposal
from agora.modules.travelinganalysis import store
from agora.modules.travelinganalysis.models import AnalysisPackage, AnalysisResult

H = "a" * 64


def _worker_pass(db, prefix: str) -> list[str]:
    """Run this module's jobs the way the worker picks them: only those the release gate allows."""
    ran = [j for j in all_jobs() if j.name.startswith(prefix) and release.job_allowed(j)]
    for j in ran:
        j.func(db)
    db.commit()
    db.expire_all()
    return sorted(j.name for j in ran)


def _check_with_secret(db, a, b, expires_at) -> tuple[str, str]:
    s = RefereeSession(a_kind="user", a_id=a.id, b_kind="user", b_id=b.id, proposed_by=a.id, status="approved",
                       questions=[], expires_at=expires_at)
    db.add(s)
    db.flush()
    keys.new_session_key(s)
    ct, nonce, dek = keys.encrypt(s, "a", b"unpublished idea")
    db.add(RefereeSecret(session_id=s.id, side="a", submitted_by=a.id, sha256=H, ciphertext=ct, nonce=nonce,
                         wrapped_dek=dek))
    db.commit()
    return s.id, s.key_ref


def test_referee_secrets_are_erased_on_time_while_it_is_off(launch, db, make_user):
    a, b = make_user("Ada"), make_user("Ben")
    assert not release.is_running("referee")
    due, key = _check_with_secret(db, a, b, utcnow() - timedelta(minutes=1))
    later, _ = _check_with_secret(db, a, b, utcnow() + timedelta(days=3))
    assert _worker_pass(db, "referee.") == ["referee.destroy_pending_keys", "referee.expire_due"]
    s, x = db.get(RefereeSession, due), db.query(RefereeSecret).filter_by(session_id=due).one()
    assert s.status == "expired" and s.erased_at and s.key_destroyed_at
    assert x.ciphertext is None and x.wrapped_dek is None
    with pytest.raises(KeyServiceError):
        get_key_service().wrap(key, b"k" * 32, b"")
    assert db.get(RefereeSession, later).status == "approved"  # not due yet: left alone


def test_a_key_that_could_not_be_destroyed_is_tried_again_while_referee_is_off(launch, db, make_user, monkeypatch):
    a, b = make_user("Ada"), make_user("Ben")
    sid, _ = _check_with_secret(db, a, b, utcnow() - timedelta(minutes=1))

    def down(_ref):
        raise KeyServiceError("down")

    with monkeypatch.context() as m:
        m.setattr(get_key_service(), "destroy", down, raising=False)
        _worker_pass(db, "referee.")
        assert db.get(RefereeSession, sid).key_destroyed_at is None
    _worker_pass(db, "referee.")
    assert db.get(RefereeSession, sid).key_destroyed_at is not None


def test_traveling_code_and_unreleased_rows_go_while_it_is_off(launch, db, make_user, tmp_path):
    launch.setenv("AGORA_TA_PACKAGE_DIR", str(tmp_path / "packages"))
    req, own = make_user("Requester"), make_user("Owner")
    g = create_group(db, "Lab", own.id)

    def package(expires_at) -> str:
        p = AnalysisPackage(requester_id=req.id, owner_group_id=g.id, title="T", code_sha256=H, manifest={},
                            status="ran", expires_at=expires_at)
        db.add(p)
        db.flush()
        db.add(AnalysisResult(package_id=p.id, status="pending", columns=["n"], rows=[[12]]))
        store._write(store.archive_path(p.id), b"code")
        return p.id

    due, later = package(utcnow() - timedelta(minutes=1)), package(utcnow() + timedelta(days=3))
    store._write(store.archive_path("left-behind"), b"code")  # its deletion failed earlier
    db.commit()
    assert _worker_pass(db, "travelinganalysis.") == ["travelinganalysis.expire_due", "travelinganalysis.sweep_code"]
    assert db.get(AnalysisPackage, due).status == "expired"
    assert db.query(AnalysisResult).filter_by(package_id=due).one().rows is None
    assert store.stored_archives() == [later] and db.get(AnalysisPackage, later).status == "ran"
    assert db.query(AnalysisResult).filter_by(package_id=later).one().rows == [[12]]


def test_an_unsigned_sheet_goes_with_its_room_while_score_is_off(launch, db, make_user):
    ma, da = make_user("ModelAdmin"), make_user("DataAdmin")
    gm, gd = create_group(db, "ModelCo", ma.id), create_group(db, "DataLab", da.id)

    def proposal(status: str, room: str) -> str:
        p = ScoreProposal(model_group_id=gm.id, data_group_id=gd.id, pair_key="x", proposed_by=ma.id, title="Eval",
                          status=status, session_id=room, sheet={"accuracy": 0.91}, sheet_sha256=H)
        db.add(p)
        db.flush()
        return p.id

    unsigned, signed = proposal("scored", "room1"), proposal("released", "room2")
    assert not release.is_running("score") and _worker_pass(db, "score.") == []  # nothing else of Score runs
    for room in ("room1", "room2"):
        events.publish(db, "neutralground.wiped", {"session_id": room, "reason": "expired"})
    db.commit()
    db.expire_all()
    assert (db.get(ScoreProposal, unsigned).status, db.get(ScoreProposal, unsigned).sheet) == ("wiped", None)
    assert db.get(ScoreProposal, signed).sheet == {"accuracy": 0.91}  # both groups signed this one: it stays

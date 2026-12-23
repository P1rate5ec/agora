"""Awards and votes for things that belong to a switched-off module are refused while it is off (release registry)."""
from __future__ import annotations

import pytest

from agora.modules.reputation import awards, karma
from tests.conftest import auth

OFF_TARGETS = {"assist": "ASSISTS", "missingpiece": "MISSINGPIECE", "vault_entry": "VAULT"}


def test_every_target_kind_has_an_owner():
    assert set(awards.TARGET_KIND_MODULE) == awards.TARGET_KINDS


@pytest.mark.parametrize("target_kind", sorted(OFF_TARGETS))
def test_award_target_of_an_off_module_is_refused_and_comes_back(client, db, make_user, monkeypatch, target_kind):
    giver, rec = make_user(), make_user()
    body = {"kind": "peer", "receiver_id": rec.id, "target_kind": target_kind, "target_id": "x1"}
    monkeypatch.setenv(f"AGORA_FEATURE_{OFF_TARGETS[target_kind]}", "off")
    r = client.post("/v1/reputation/awards", json=body, headers=auth(giver))
    assert r.status_code == 400 and "target_kind" in r.text
    # the same answer as a kind that never existed
    other = client.post("/v1/reputation/awards", json=body | {"target_kind": "nonsense"}, headers=auth(giver))
    assert (other.status_code, other.json()) == (r.status_code, r.json())
    monkeypatch.delenv(f"AGORA_FEATURE_{OFF_TARGETS[target_kind]}")
    assert client.post("/v1/reputation/awards", json=body, headers=auth(giver)).status_code == 200


def test_launch_manifest_accepts_only_core_target_kinds(monkeypatch):
    monkeypatch.setenv("AGORA_FEATURES_ENABLED", "launch")
    assert awards.target_kinds() == {"post", "answer", "message", "group", "other"}


@pytest.mark.parametrize("source,module", sorted(karma.SOURCE_MODULE.items()))
def test_votes_from_an_off_module_count_for_nothing(db, make_user, monkeypatch, source, module):
    """Both vote sources are core today (they cannot be switched off), so the registry is stubbed here: the check
    stays in place for a source whose module could be off."""
    from datetime import timedelta

    from agora.core import release
    from agora.core.ids import utcnow

    voter, author = make_user(), make_user()
    voter.created_at = utcnow() - timedelta(days=30)
    db.flush()
    real = release.is_running
    monkeypatch.setattr(release, "is_running", lambda m: m != module and real(m))
    assert karma.record_vote(db, source=source, kind="post", item_id="i1", voter_id=voter.id, value=1,
                             author_id=author.id) is False
    monkeypatch.setattr(release, "is_running", real)
    assert karma.record_vote(db, source=source, kind="post", item_id="i1", voter_id=voter.id, value=1,
                             author_id=author.id) is True


def test_unknown_vote_source_counts_for_nothing():
    assert karma.source_running("nonexistent") is False

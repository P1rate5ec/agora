"""Fail-closed safety checks are counted by name for staff (names and counts only)."""
import logging

from agora.modules.staffaudit import safety_metrics
from tests.conftest import auth


def test_counts_by_check_name_and_keeps_no_arguments(client, make_user):
    safety_metrics.install()
    safety_metrics.install()  # idempotent: one handler, one count per line
    safety_metrics.reset()
    log = logging.getLogger("agora.feed")
    log.warning("safety_check_failed check=is_blocked")
    log.warning("safety_check_failed check=is_blocked", exc_info=False)
    log.error("safety_check_failed check=search_import module=%s", "secret-module-name")
    log.warning("safety_check_failed")
    log.warning("something else entirely check=is_blocked")
    admin = make_user("A")
    r = client.get("/v1/staffaudit/safety-checks", headers=auth(admin, "admin"))
    assert r.status_code == 200, r.text
    body = r.json()
    counts = {c["check"]: c["count"] for c in body["checks"]}
    assert counts == {"is_blocked": 2, "search_import": 1, "unnamed": 1} and body["total"] == 4
    assert body["checks"][0]["check"] == "is_blocked" and body["checks"][0]["last_at"] >= body["checks"][0]["first_at"]
    assert "secret-module-name" not in r.text


def test_admin_only(client, make_user):
    assert client.get("/v1/staffaudit/safety-checks", headers=auth(make_user(), "moderator")).status_code == 403
    assert client.get("/v1/staffaudit/safety-checks", headers=auth(make_user())).status_code == 403


def test_a_real_fail_closed_check_is_counted(client, db, make_user, monkeypatch):
    from agora.modules.moderation import api as mod_api

    safety_metrics.install()
    safety_metrics.reset()
    me = make_user("Me")
    make_user("Ada Lovelace")

    def broken(*a, **kw):
        raise RuntimeError("down")

    monkeypatch.setattr(mod_api, "blocked_ids", broken)
    client.get("/v1/search", params={"q": "lovelace", "type": "people"}, headers=auth(me))
    assert any(c["check"] == "search_blocked_ids" for c in safety_metrics.snapshot()["checks"])

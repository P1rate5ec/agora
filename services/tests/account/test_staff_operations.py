"""Staff operations on accounts: unfinished set-ups (list, retry one, retry all) and what the audit log keeps."""
from sqlalchemy import select

from agora.modules.account.models import AccountProvisioning
from agora.modules.staffaudit.models import StaffAccess
from tests.conftest import auth


def _actions(db) -> list[str]:
    db.expire_all()
    return list(db.scalars(select(StaffAccess.action).order_by(StaffAccess.at)))


def _failed(db, user, error="BridgeError: person@example.org is already in use"):
    user.zulip_user_id = None
    db.add(AccountProvisioning(user_id=user.id, zulip_status="failed", mastodon_status="ok", zulip_error=error, attempts=3))
    db.commit()


def test_list_shows_the_error_class_but_not_its_text(client, db, make_user):
    mod, stuck = make_user("M"), make_user("S")
    _failed(db, stuck)
    r = client.get("/v1/account/admin/provisioning", headers=auth(mod, "moderator"))
    assert r.status_code == 200, r.text
    assert r.json()["total"] == 1
    item = r.json()["items"][0]
    assert item["user_id"] == stuck.id and item["chat"] == "failed" and item["error"] == "BridgeError"
    assert "person@example.org" not in r.text and "S" != item.get("display_name")
    assert client.get("/v1/account/admin/provisioning", headers=auth(stuck)).status_code == 403


def test_retry_one_and_all_are_admin_only_audited_and_idempotent(client, db, make_user, chat):
    admin, mod, a, b = make_user("A"), make_user("M"), make_user("X"), make_user("Y")
    _failed(db, a)
    _failed(db, b)
    one = f"/v1/account/admin/provisioning/{a.id}/retry"
    assert client.post(one, headers=auth(mod, "moderator")).status_code == 403
    r = client.post(one, headers=auth(admin, "admin"))
    assert r.status_code == 200 and r.json()["chat"] == "ok", r.text
    db.expire_all()
    first = a.zulip_user_id
    assert first
    assert client.post(one, headers=auth(admin, "admin")).status_code == 200
    db.expire_all()
    assert a.zulip_user_id == first  # the account that exists is kept
    assert client.post("/v1/account/admin/provisioning/retry", headers=auth(admin, "admin")).json() == {"retried": 1}
    assert client.get("/v1/account/admin/provisioning", headers=auth(admin, "admin")).json()["items"] == []
    assert client.post("/v1/account/admin/provisioning/nobody/retry", headers=auth(admin, "admin")).status_code == 404
    acts = _actions(db)
    assert acts.count("account.provisioning_retry") == 2 and acts.count("account.provisioning_retry_all") == 1


def test_reading_engine_state_is_logged(client, db, make_user):
    mod, u = make_user("M"), make_user("U")
    assert client.get(f"/v1/account/admin/users/{u.id}/engines", headers=auth(mod, "moderator")).status_code == 200
    assert "account.engines_view" in _actions(db)

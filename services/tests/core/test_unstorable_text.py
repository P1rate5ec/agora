"""A value the database refuses (on Postgres: a NUL character) is a 400 with a plain message, not a 500."""
from __future__ import annotations

from sqlalchemy.exc import DataError

from tests.conftest import auth


def test_database_refusal_is_a_plain_400(client, make_user, monkeypatch):
    from agora.modules.publishing import manuscripts

    def refuse(*_args, **_kw):
        raise DataError("select secret-value", {}, ValueError("NUL (0x00) bytes"))

    monkeypatch.setattr(manuscripts, "create", refuse)
    r = client.post("/v1/publishing/manuscripts", headers=auth(make_user("Ada")), json={"group_id": "g", "title": "T"})
    assert r.status_code == 400 and r.json() == {"detail": "That text has characters that cannot be stored."}


def test_nul_in_an_id_never_crashes(client, make_user):
    assert client.get("/v1/groups/a%00b", headers=auth(make_user("Ada"))).status_code in (400, 403, 404, 422)

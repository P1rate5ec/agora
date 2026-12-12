"""Pen test #5 regression: 422 bodies must not echo submitted values or internal model paths (agora/main.py)."""
from __future__ import annotations

from agora.main import safe_validation_errors
from tests.conftest import auth

SECRET = "my-secret-search-term-123"


def test_query_validation_error_does_not_echo_the_value(client, make_user):
    me = make_user("Me")
    r = client.get("/v1/search", params={"q": "kelp", "type": SECRET, "limit": SECRET}, headers=auth(me))
    assert r.status_code == 422
    assert SECRET not in r.text
    for d in r.json()["detail"]:
        assert set(d) == {"loc", "msg", "type"} and d["loc"][0] == "query" and len(d["loc"]) == 2
    assert {d["loc"][1] for d in r.json()["detail"]} == {"type", "limit"}


def test_body_errors_keep_only_where_and_field_name():
    raw = [{"type": "string_too_long", "loc": ("body", "ProfileIn", "links", 3, "url"), "msg": "too long",
            "input": SECRET, "ctx": {"max_length": 5}, "url": "https://errors.pydantic.dev/x"},
           {"type": "value_error", "loc": ("body", "name"), "msg": f"Value error, {SECRET} is taken", "input": SECRET}]
    out = safe_validation_errors(raw)
    assert out == [{"loc": ["body", "url"], "msg": "too long", "type": "string_too_long"},
                   {"loc": ["body", "name"], "msg": "Value is not valid", "type": "value_error"}]

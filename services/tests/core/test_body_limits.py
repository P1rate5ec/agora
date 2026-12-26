"""How big a request body the API really accepts. This is the only bound on free-form `dict` fields: 1 MiB on every
route, whether the length is declared or the body is chunked; 12 MiB only on the file and photo uploads."""
from __future__ import annotations

import io
import json

import pytest
from PIL import Image

from agora.core.config import get_settings
from agora.core.http import UPLOAD_PATH_PATTERNS
from tests.conftest import auth

MIB = 1024 * 1024
FREE_FORM = "/v1/avatars/me/builder"  # {"spec": {...}}: a dict field
FIGURE = "/v1/publishing/manuscripts/nope/figures"


def _chunks(body: bytes, size: int = 64 * 1024):
    for i in range(0, len(body), size):
        yield body[i:i + size]


def _spec(total: int) -> bytes:
    pad = total - len(json.dumps({"spec": {"x": ""}}))
    return json.dumps({"spec": {"x": "a" * pad}}).encode()


def test_defaults():
    s = get_settings()
    assert (s.max_body_bytes, s.upload_max_body_bytes) == (MIB, 12 * MIB)
    assert [p.pattern for p in UPLOAD_PATH_PATTERNS] == [
        r"^/v1/(feed/media|avatars/me/photo)$",
        r"^/v1/publishing/manuscripts/[^/]+/figures$",
        r"^/v1/travelinganalysis/packages/[^/]+/archive$",
        r"^/v1/travelinganalysis/datasets/[^/]+/files$",
        r"^/v1/score/proposals/[^/]+/inputs$",
        r"^/v1/neutralground/sessions/[^/]+/inputs$",
        r"^/v1/ftlabs/engagements/[^/]+/sources/[^/]+/file$",
    ]


@pytest.mark.parametrize("chunked", [False, True])
@pytest.mark.parametrize("size,refused", [(MIB, False), (MIB + 1, True), (5 * MIB, True)])
def test_free_form_body_stops_at_one_mib(client, make_user, chunked, size, refused):
    body = _spec(size)
    assert len(body) == size
    r = client.put(FREE_FORM, content=_chunks(body) if chunked else body,
                   headers={**auth(make_user()), "Content-Type": "application/json"})
    assert ("content-length" in r.request.headers) is not chunked
    assert (r.status_code == 413) is refused, r.text[:200]


@pytest.mark.parametrize("chunked", [False, True])
def test_only_the_file_uploads_take_twelve_mib(client, make_user, chunked):
    h = {**auth(make_user()), "Content-Type": "multipart/form-data; boundary=b"}
    head = b'--b\r\nContent-Disposition: form-data; name="file"; filename="f.png"\r\nContent-Type: image/png\r\n\r\n'

    def send(method: str, path: str, size: int) -> int:
        body = head + b"x" * (size - len(head) - 9) + b"\r\n--b--\r\n"
        assert len(body) == size
        return client.request(method, path, content=_chunks(body) if chunked else body, headers=h).status_code

    assert send("POST", FIGURE, 12 * MIB) != 413
    assert send("POST", FIGURE, 12 * MIB + 1) == 413
    lab_file = "/v1/ftlabs/engagements/e1/sources/s1/file"  # the other upload route: same allowance, nothing beside it
    assert send("POST", lab_file, 12 * MIB) != 413
    assert send("POST", lab_file, 12 * MIB + 1) == 413
    if not chunked:  # no such route: a chunked body is never read, so only a declared length can be refused
        assert send("POST", lab_file + "/x", MIB + 1) == 413
    for method, path in (("POST", FIGURE + "/x"), ("PATCH", FIGURE), ("POST", "/v1/publishing/manuscripts"),
                         ("POST", "/v1/payments/webhooks/fake"), ("POST", "/v1/nowhere")):
        assert send(method, path, 2 * MIB) in ((404, 405, 413) if chunked else (413,)), (method, path)


@pytest.mark.parametrize("path,data", [("/v1/feed/media", {"alt": "Noise"}), ("/v1/avatars/me/photo", {})])
def test_a_phone_photo_fits(client, make_user, path, data):
    """Both screens promise "up to 8 MB". A photo straight from a phone is 2 to 6 MB: the general 1 MiB limit used to
    refuse it before the route saw it."""
    out = io.BytesIO()
    Image.effect_noise((2400, 1800), 90).convert("RGB").save(out, "JPEG", quality=92)
    assert 2 * MIB < len(out.getvalue()) < 8 * MIB
    r = client.post(path, files={"file": ("photo.jpg", out.getvalue(), "image/jpeg")}, data=data, headers=auth(make_user()))
    assert r.status_code in (200, 201), (r.status_code, r.text[:200])


def test_deeply_nested_json_is_a_plain_refusal(client, make_user):
    body = b'{"spec":' * 100_000 + b"1" + b"}" * 100_000
    r = client.put(FREE_FORM, content=body, headers={**auth(make_user()), "Content-Type": "application/json"})
    assert r.status_code in (400, 422)

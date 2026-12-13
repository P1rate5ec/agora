"""Third-pass audit P2-7: who sees a member's uploaded picture is the member's choice, with private defaults."""
from __future__ import annotations

import io

from PIL import Image

from tests.conftest import auth

ME = "/v1/avatars/me/photo-visibility"


def _upload(client, user) -> None:
    out = io.BytesIO()
    Image.new("RGB", (640, 480), (90, 30, 200)).save(out, "JPEG")
    r = client.post("/v1/avatars/me/photo", files={"file": ("me.jpg", out.getvalue(), "image/jpeg")},
                    headers=auth(user))
    assert r.status_code == 200, r.text


def _sees_photo(client, owner, viewer) -> bool:
    v = client.get(f"/v1/avatars/user/{owner.id}", headers=auth(viewer)).json()
    img = client.get(f"/v1/avatars/user/{owner.id}/photo", headers=auth(viewer))
    assert (v["mode"] == "photo") == (img.status_code == 200)
    return img.status_code == 200


def test_default_is_connections_and_strangers_get_the_builder(client, db, make_user, monkeypatch):
    owner, stranger, friend = make_user(), make_user(), make_user()
    _upload(client, owner)
    got = client.get(ME, headers=auth(owner)).json()
    assert got["photo_visibility"] == "matches" and got["levels"] == ["public", "followers", "matches", "private"]
    assert client.get("/v1/avatars/me", headers=auth(owner)).json()["photo_visibility"] == "matches"
    assert not _sees_photo(client, owner, stranger)
    assert client.get(f"/v1/avatars/user/{owner.id}", headers=auth(stranger)).json()["photo_url"] is None
    from agora.modules.requests import api as requests_api

    monkeypatch.setattr(requests_api, "are_connected", lambda d, a, b: {a, b} == {owner.id, friend.id})
    assert _sees_photo(client, owner, friend)
    img = client.get(f"/v1/avatars/user/{owner.id}/photo", headers=auth(friend))
    assert "no-store" in img.headers["cache-control"] and "private" in img.headers["cache-control"]
    assert _sees_photo(client, owner, owner)


def test_public_private_and_followers_levels(client, db, make_user, monkeypatch):
    owner, stranger, friend = make_user(), make_user(), make_user()
    _upload(client, owner)
    from agora.modules.requests import api as requests_api

    monkeypatch.setattr(requests_api, "are_connected", lambda d, a, b: {a, b} == {owner.id, friend.id})
    r = client.put(ME, json={"photo_visibility": "public"}, headers=auth(owner))
    assert r.status_code == 200 and r.json()["photo_visibility"] == "public"
    assert _sees_photo(client, owner, stranger)
    assert "no-store" not in client.get(f"/v1/avatars/user/{owner.id}/photo", headers=auth(stranger)).headers["cache-control"]
    client.put(ME, json={"photo_visibility": "followers"}, headers=auth(owner))
    assert not _sees_photo(client, owner, stranger) and _sees_photo(client, owner, friend)
    client.put(ME, json={"photo_visibility": "private"}, headers=auth(owner))
    assert not _sees_photo(client, owner, friend) and _sees_photo(client, owner, owner)
    assert client.put(ME, json={"photo_visibility": "everyone"}, headers=auth(owner)).status_code == 422


def test_younger_members_default_and_blocks(client, db, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_MIN_AGE", "13")  # a younger member (13-17) is a member only while the minimum is 13
    kid = make_user("Kid", age_checked=True, adult_confirmed=False)
    adult = make_user("Adult", age_checked=True, adult_confirmed=True)
    _upload(client, kid)
    assert client.get(ME, headers=auth(kid)).json()["photo_visibility"] == "matches"
    client.put(ME, json={"photo_visibility": "public"}, headers=auth(kid))
    assert not _sees_photo(client, kid, adult)  # the teen rule still applies on top of any level
    owner, blocked = make_user(), make_user()
    _upload(client, owner)
    client.put(ME, json={"photo_visibility": "public"}, headers=auth(owner))
    from agora.modules.moderation import service as mod_service

    mod_service.block(db, owner.id, blocked.id)
    db.commit()
    assert client.get(f"/v1/avatars/user/{owner.id}", headers=auth(blocked)).status_code == 404
    assert client.get(f"/v1/avatars/user/{owner.id}/photo", headers=auth(blocked)).status_code == 404


def test_making_a_public_photo_private_takes_effect_at_once(client, db, make_user):
    """Review L6: no client or proxy may reuse a public picture without asking; a visibility change changes the URL."""
    owner, stranger = make_user(), make_user()
    _upload(client, owner)
    client.put(ME, json={"photo_visibility": "public"}, headers=auth(owner))
    url_public = client.get(f"/v1/avatars/user/{owner.id}", headers=auth(stranger)).json()["photo_url"]
    img = client.get(f"/v1/avatars/user/{owner.id}/photo", headers=auth(stranger))
    cc = img.headers["cache-control"]
    assert "no-cache" in cc and "max-age" not in cc and img.headers["etag"]
    again = client.get(f"/v1/avatars/user/{owner.id}/photo", headers={**auth(stranger), "If-None-Match": img.headers["etag"]})
    assert again.status_code == 304
    client.put(ME, json={"photo_visibility": "private"}, headers=auth(owner))
    # the cached copy's revalidation is refused now, not after a day
    gone = client.get(f"/v1/avatars/user/{owner.id}/photo", headers={**auth(stranger), "If-None-Match": img.headers["etag"]})
    assert gone.status_code == 404
    url_owner = client.get("/v1/avatars/me", headers=auth(owner)).json()["photo_url"]
    assert url_owner != url_public

"""Avatar builder, uploaded picture (metadata stripped), unlocks by rank, who sees what, erasure."""
from __future__ import annotations

import io

from PIL import Image

from agora.modules.avatars import api, catalogue, service
from tests.conftest import auth


def _jpeg_with_gps() -> bytes:
    img = Image.new("RGB", (900, 600), (200, 80, 120))
    exif = Image.Exif()
    exif[0x010F] = "SecretCam"  # Make
    exif[0x010E] = "lat 43.65 lon -79.38"  # ImageDescription standing in for GPS text
    out = io.BytesIO()
    img.save(out, "JPEG", exif=exif)
    return out.getvalue()


def test_default_and_builder_save(client, db, make_user):
    u = make_user()
    me = client.get("/v1/avatars/me", headers=auth(u)).json()
    assert me["mode"] == "builder" and me["has_photo"] is False
    # a starter look picked from the id, like Reddit; fantasy skin tones only, so no human skin colour is assigned
    assert me["spec"] == catalogue.seeded_default(u.id) and me["spec"]["skin"] in ("lilac", "mint")
    assert client.get("/v1/avatars/me", headers=auth(u)).json()["spec"] == me["spec"]  # stable
    r = client.put("/v1/avatars/me/builder", json={"spec": {"hair": "curly", "eyes": "round_glasses"}}, headers=auth(u))
    assert r.status_code == 200, r.text
    assert r.json()["spec"]["hair"] == "curly" and r.json()["spec"]["top"] == me["spec"]["top"]  # the rest is kept
    assert client.put("/v1/avatars/me/builder", json={"spec": {"hair": "mohawk-of-doom"}}, headers=auth(u)).status_code == 400
    assert client.put("/v1/avatars/me/builder", json={"spec": {"nope": "x"}}, headers=auth(u)).status_code == 400


def test_sky_objects_unlock_by_rank(client, db, make_user, monkeypatch):
    u = make_user()
    cat = client.get("/v1/avatars/catalogue", headers=auth(u)).json()
    cosmos = {o["id"]: o["locked"] for s in cat["slots"] if s["id"] == "cosmos" for o in s["options"]}
    assert cosmos == {"none": False, "moon": False, "planet": True, "star": True, "nebula": True, "galaxy": True}
    assert client.put("/v1/avatars/me/builder", json={"spec": {"cosmos": "galaxy"}}, headers=auth(u)).status_code == 400
    monkeypatch.setattr(service, "rank_step", lambda d, uid: 21)
    assert client.put("/v1/avatars/me/builder", json={"spec": {"cosmos": "galaxy"}}, headers=auth(u)).status_code == 200


def test_upload_strips_metadata_and_squares(client, db, make_user):
    u, viewer = make_user(), make_user()
    r = client.post("/v1/avatars/me/photo", files={"file": ("me.jpg", _jpeg_with_gps(), "image/jpeg")}, headers=auth(u))
    assert r.status_code == 200, r.text
    assert r.json()["mode"] == "photo" and r.json()["photo_url"].startswith(f"/v1/avatars/user/{u.id}/photo")
    # Since audit P2-7 the default is connections only; this test is about the bytes, so open it to members.
    client.put("/v1/avatars/me/photo-visibility", json={"photo_visibility": "public"}, headers=auth(u))
    db.commit()
    img = client.get(f"/v1/avatars/user/{u.id}/photo", headers=auth(viewer))
    assert img.status_code == 200 and img.headers["content-type"] == "image/webp"
    assert b"SecretCam" not in img.content and b"43.65" not in img.content and b"Exif" not in img.content
    pic = Image.open(io.BytesIO(img.content))
    assert pic.size == (512, 512) and not pic.info.get("exif")
    assert client.post("/v1/avatars/me/photo", files={"file": ("x.jpg", b"not an image", "image/jpeg")},
                       headers=auth(u)).status_code == 400


def test_switch_back_and_delete_photo(client, db, make_user):
    u = make_user()
    client.post("/v1/avatars/me/photo", files={"file": ("me.jpg", _jpeg_with_gps(), "image/jpeg")}, headers=auth(u))
    assert client.put("/v1/avatars/me/mode", json={"mode": "builder"}, headers=auth(u)).json()["mode"] == "builder"
    assert client.put("/v1/avatars/me/mode", json={"mode": "photo"}, headers=auth(u)).json()["mode"] == "photo"
    out = client.delete("/v1/avatars/me/photo", headers=auth(u)).json()
    assert out["has_photo"] is False and out["mode"] == "builder"
    assert client.put("/v1/avatars/me/mode", json={"mode": "photo"}, headers=auth(u)).status_code == 400


def test_younger_members_picture_only_for_allowed_viewers(client, db, make_user, monkeypatch):
    teen, stranger = make_user(), make_user()
    client.post("/v1/avatars/me/photo", files={"file": ("me.jpg", _jpeg_with_gps(), "image/jpeg")}, headers=auth(teen))
    db.commit()
    from agora.modules.moderation import api as mod

    monkeypatch.setattr(mod, "teen_pair_allowed", lambda d, a, b: False)
    v = client.get(f"/v1/avatars/user/{teen.id}", headers=auth(stranger)).json()
    assert v["mode"] == "builder" and v["photo_url"] is None
    assert client.get(f"/v1/avatars/user/{teen.id}/photo", headers=auth(stranger)).status_code == 404
    assert client.get(f"/v1/avatars/user/{teen.id}", headers=auth(teen)).json()["mode"] == "photo"


def test_blocked_sees_nothing_and_batch(client, db, make_user, monkeypatch):
    a, b, c = make_user(), make_user(), make_user()
    from agora.modules.moderation import api as mod

    monkeypatch.setattr(mod, "is_blocked", lambda d, x, y: {x, y} == {a.id, b.id})
    assert client.get(f"/v1/avatars/user/{a.id}", headers=auth(b)).status_code == 404
    items = client.get(f"/v1/avatars/batch?ids={a.id},{c.id}", headers=auth(b)).json()["items"]
    assert items[a.id] is None and items[c.id]["mode"] == "builder"


def test_agents_cannot_upload_and_staff_removal_deletes_bytes(client, db, make_user):
    owner = make_user()
    agent = make_user(is_agent=True, owner_user_id=owner.id)
    assert client.post("/v1/avatars/me/photo", files={"file": ("a.jpg", _jpeg_with_gps(), "image/jpeg")},
                       headers=auth(agent)).status_code == 403
    client.post("/v1/avatars/me/photo", files={"file": ("me.jpg", _jpeg_with_gps(), "image/jpeg")}, headers=auth(owner))
    mod_user = make_user()
    assert client.post(f"/v1/avatars/staff/{owner.id}/remove-photo", json={"reason": "not allowed"},
                       headers=auth(owner)).status_code == 403
    r = client.post(f"/v1/avatars/staff/{owner.id}/remove-photo", json={"reason": "legal floor"},
                    headers=auth(mod_user, "moderator"))
    assert r.status_code == 200, r.text
    me = client.get("/v1/avatars/me", headers=auth(owner)).json()
    assert me["has_photo"] is False and me["photo_removed_reason"] == "legal floor"
    assert service._row(db, owner.id).photo is None


def test_export_and_erasure(db, make_user):
    u = make_user()
    service.set_builder(db, u.id, {"hair": "bun"})
    assert api.export_user_data(db, u.id)["spec"]["hair"] == "bun"
    assert api.delete_user_data(db, u.id) == 1
    assert api.avatar_for(db, u.id, u.id)["spec"] == catalogue.seeded_default(u.id)

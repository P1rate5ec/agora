# avatars: avatar builder and profile picture

the founder 2026-12-10: members get a Reddit-style avatar builder (same flat style as the cosmic ladder badges; tier unlocks
are fine) AND can upload their own picture. Launch core.

## What it does
- **Builder:** parts in `data/catalogue.json` (background, sky object, skin, hair, hair colour, eyes, mouth, top, top
  colour, extra). The web draws them (`web/src/components/avatar/AvatarArt.tsx`, colours kept equal by a test).
  Options with `min_step` unlock with rank: the sky object is the tier object of the rank badges (moon at Scholar,
  planet at Encyclopedist, star at Psychohistorian, nebula at First Speaker, galaxy at Bombadil); star pin and orbit
  halo are extras. A member who never opened the builder gets a starter look picked from their id (like Reddit), with
  the two fantasy skin tones only, so nobody is assigned a human skin colour.
- **Picture:** JPEG/PNG/WebP/GIF up to 8 MB, re-encoded from pixels only to a 512x512 WebP (EXIF/GPS, camera data, ICC,
  comments, PNG text all gone; first frame of a GIF). Stored in Postgres (`photo` column; ~20-60 KB each).
- Mode `builder` or `photo`; members switch freely. Deleting the picture falls back to the builder avatar.

## Privacy and safety
- A picture of a younger member is shown only to viewers `moderation.api.teen_pair_allowed` allows; everyone else
  sees their builder avatar. Blocked pairs see nothing (404). Banned/deleted members' avatars are not served.
- The picture route needs the member's token (`Cache-Control: private`), so the web fetches it as a blob.
- Pictures are never sent to an AI model. Moderators can remove a picture (`POST /staff/{user_id}/remove-photo`,
  reason required, staff-audited): the bytes are deleted, the member sees the reason.
- Rate limits: 120 builder saves and 20 uploads per member per hour.

## Routes (`/v1/avatars`)
`GET /catalogue` (with `locked` per option for the caller) · `GET /me` · `PUT /me/builder` {spec, use} ·
`PUT /me/mode` {mode} · `POST /me/photo` (multipart `file`) · `GET /me/photo` · `DELETE /me/photo` ·
`GET /batch?ids=a,b` (<=100) · `GET /user/{id}` · `GET /user/{id}/photo` · staff `POST /staff/{user_id}/remove-photo`.

## api.py
`avatar_for(db, user_id, viewer_id)`, `avatars_for(db, user_ids, viewer_id)`, `export_user_data`, `delete_user_data`.

## Events
Consumes `user.deleted`. Publishes none.

## Not done yet
- The chat and feed engines still show their own default pictures inside their own screens; pushing the Agora avatar
  into them needs a bridge change.
- No member report flow for pictures yet (moderators can remove; reporting goes through the profile report).
- Mobile (Flutter) app does not draw builder avatars yet.

# avatars: avatar builder and profile picture

The founder 2026-12-10: members get a Reddit-style avatar builder (same flat style as the cosmic ladder badges; tier unlocks
are fine) AND can upload their own picture. Launch core.

## What it does
- **Builder:** parts in `data/catalogue.json` (background, sky object, skin, hair, hair colour, eyes, mouth, top, top
  colour, extra). The web draws them (`web/src/components/avatar/AvatarArt.tsx`), and so does the phone app
  (`mobile/lib/agora/widgets/avatar_art.dart`); a test on each side keeps the colours equal, the phone's also the option ids.
  Options with `min_step` unlock with rank: the sky object is the tier object of the rank badges (moon at Scholar,
  planet at Encyclopedist, star at Psychohistorian, nebula at First Speaker, galaxy at Bombadil); star pin and orbit
  halo are extras. A member who never opened the builder gets a starter look picked from their id (like Reddit), with
  the two fantasy skin tones only, so nobody is assigned a human skin colour.
- **Picture:** JPEG/PNG/WebP/GIF up to 8 MB, re-encoded from pixels only to a 512x512 WebP (EXIF/GPS, camera data, ICC,
  comments, PNG text all gone; first frame of a GIF). Stored in Postgres (`photo` column; ~20-60 KB each).
- **Upload limits (audit P2-6).** Before any pixel is decoded: at most 8 MB, the type is read from the content with only
  the JPEG/PNG/WebP/GIF decoders allowed (never the file name or Content-Type), at most 16 MP read from the header
  (Pillow's `MAX_IMAGE_PIXELS` is set to the same), and pictures above 4 MP with more than 250 pixels per byte
  (decompression bombs such as a 40 KB 40 MP PNG) are refused. JPEGs decode at reduced scale (`draft`), others are
  shrunk before the RGBA copy. The route decodes on the avatars' own executor (2 threads per process,
  `DECODE_SLOTS`, never the worker threads shared by every sync route; review M5), with at most `DECODE_QUEUE` (2)
  more waiting; beyond that an upload gets 503 with `Retry-After: 30` at once.
- `moderation.api.check_image` sees the original bytes before the picture is stored: 400 for a known picture, 503 while the check
  is on and cannot answer (moderation README, off by default).
- Mode `builder` or `photo`; members switch freely. Deleting the picture falls back to the builder avatar.

## Privacy and safety
- **Picture visibility (audit P2-7).** Each member chooses who sees their uploaded picture: `photo_visibility` =
  `public` (every signed-in member) | `followers` | `matches` (connections) | `private` (only me). The names mirror the
  profile's per-field levels (`profile.service.LEVELS`; profile.api does not expose them, so they are copied here).
  `followers` is treated as connections only (the feed-follow lookup is a network call an image route must not make;
  stricter, never wider). Default `matches` for everyone, younger members included (who also stay under the teen
  rule whatever level they pick). Viewers below the level get the builder avatar (`mode: builder`, `photo_url: null`)
  and 404 on `/photo`, the same answer as when no picture exists. A restricted picture is served with
  `Cache-Control: private, no-store`; a public one is `private, no-cache` with an `ETag` (a cached copy is revalidated on every use, 304 only after the visibility check; review L6), and changing the level bumps `?v=` in `photo_url`. Blocks: 404.
- A picture of a younger member is shown only to viewers `moderation.api.teen_pair_allowed` allows; everyone else
  sees their builder avatar. Blocked pairs see nothing (404). Banned/deleted members' avatars are not served.
- The picture route needs the member's token (`Cache-Control: private`), so the web fetches it as a blob.
- Pictures are never sent to an AI model. Moderators can remove a picture (`POST /staff/{user_id}/remove-photo`,
  reason required, staff-audited): the bytes are deleted, the member sees the reason.
- Rate limits: 120 builder saves and 20 uploads per member per hour.

## Routes (`/v1/avatars`)
`GET /catalogue` (with `locked` per option for the caller) · `GET /me` · `PUT /me/builder` {spec, use} ·
`PUT /me/mode` {mode} · `POST /me/photo` (multipart `file`) · `GET /me/photo` · `DELETE /me/photo` ·
`GET /me/photo-visibility` -> {photo_visibility, levels: [public, followers, matches, private], default} ·
`PUT /me/photo-visibility` {photo_visibility} -> same (422 for another value) · `GET /me` also carries
`photo_visibility` ·
`GET /batch?ids=a,b` (<=100) · `GET /user/{id}` · `GET /user/{id}/photo` · staff `POST /staff/{user_id}/remove-photo`.

## api.py
`avatar_for(db, user_id, viewer_id)`, `avatars_for(db, user_ids, viewer_id)` (same answers in a fixed number of queries, `batch.py`; never reads the picture), `export_user_data`, `delete_user_data`.

## Events
Consumes `user.deleted`. Publishes none.

## Not done yet
- The chat and feed engines still show their own default pictures inside their own screens; pushing the Agora avatar
  into them needs a bridge change.
- No member report flow for pictures yet (moderators can remove; reporting goes through the profile report).

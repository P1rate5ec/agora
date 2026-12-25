# paperrooms

Paper Rooms (Standout 5) with journal clubs, live translation (13) and literature maps (11).

## Rooms
A room is a group about one paper. Opening one never puts the member into somebody else's room:
`GET /lookup` says whether a connection has an open one, and the member chooses (`join_existing`). `audience`: `mine` = only people an admin adds; `network` = connections of
people inside may join by themselves, after `moderation.api.may_reach` for everybody in the room, checked again under the
group lock (`joining.py`). Outsiders get 404 from the room itself; `GET /{id}/door` shows those who may join the paper and
the people they know, nothing else.

- **Finding the paper** (`identifiers.py`, `resolver.py`): DOI, arXiv id or a link to either. Links are only read as text, never
  opened by the server. Not found: the room can still be made with details typed in by the host, marked as such.
- **Summary** (`generate.py`): through `agents.api.ask_llm`, labelled. Without a model or an abstract the room says so (`summary_state`)
  and offers starter questions; nothing is ever made up. Anyone inside can hide it for themselves; the host or an admin can replace it with
  their own words.
- **Who in your network cited this**: computed per viewer, never posted. Imported lists may hold works somebody only claims,
  so the wording is "may have".

## Journal clubs
Any group admin can start one; every member sees it. Meetings are set by hand first: an organiser picks a time, or one of the
suggested times (`slots.py`: inside everyone's waking hours, clock changes respected; whoever was left out before weighs more).
`auto_schedule` lets the job set the next one: counted from the time an organiser last chose, so the club keeps its weekday (or its
31st) whatever fairness does to single meetings. A cancelled meeting is not replaced within the same interval. Organisers can move or cancel a meeting, also an automatic one. Members queue papers and vote; reminders
24 h and 1 h before, which each member can mute. Video links come from `agora.core.meetings` (`meeting.py`, signed per member when opened).

## Routes (`/v1/paperrooms`)
`GET|POST /` · `GET /lookup` · `GET /open` · `POST /translate` · `GET /{id}` · `GET /{id}/door|network` ·
`POST /{id}/join|leave|regenerate` · `PUT /{id}/audience|details|summary|summary/hidden` · `GET /maps/{group_id}` ·
`GET|POST /clubs` · `GET|PATCH /clubs/{id}` · `PUT /clubs/{id}/reminders` · `POST /clubs/{id}/papers` ·
`DELETE /clubs/papers/{id}` · `POST|DELETE /clubs/papers/{id}/vote` · `GET /clubs/{id}/times` · `POST /clubs/{id}/sessions|schedule` ·
`PATCH /clubs/sessions/{id}` · `POST /clubs/sessions/{id}/cancel`.
Admins: `POST /clubs/run-due`. Staff: `GET /admin/outcomes` (counts only).

## api.py, job, events
- `room_for_paper(db, identifier, creator_id) -> dict`, `schedule_due_sessions`, `export_user_data`, `delete_user_data`.
- Job `paperrooms.schedule_due_sessions` (registered in `agora/jobs.py`, every 15 minutes): one club per transaction, locked; closes finished
  meetings, sets the next one for clubs on `auto_schedule`, sends reminders once. Safe to run twice.
- Consumes `user.deleted`. Notifications: `club_session_scheduled|moved|cancelled|reminder`, link to the club, empty body.

Paper text and member text only ever go in LLM `messages`, never in a system prompt.

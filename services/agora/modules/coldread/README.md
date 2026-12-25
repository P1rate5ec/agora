# coldread (Cold Read)

Strangers get 60 seconds with your abstract, then write what they understood.

Files: `service.py` the author's side, upkeep, data rights; `readers.py` who is asked; `reading.py` the reader's side; `ai.py`;
`words.py` which words of an abstract are worth checking.

## Flow
1. **Readers** opt in with `POST /volunteer {active}`; pausing hands unopened invitations back. `GET /me`: volunteer, reads given,
   readers next time, reads left today, AI available and allowed.
2. **Authors** `POST /submissions` {title, abstract 200-4000 characters, target: anyone | outside_field | field, target_field}. The
   abstract's hash is sealed first when the seal module runs (`seal_id`; the seal holds no title). Readers = min(5, 2 + reads given): "give three, get five".
   `GET /submissions` (mine), `GET /submissions/{id}`, `POST .../close`, `DELETE`.
3. **Matching** never picks the author, group members, connections, co-authors (claimed ones too), anyone blocked or unreachable
   (`moderation.may_reach`), or a pair kept apart. New faces first, then the least busy. Checked again when the read opens.
   At most readers + 2 people ever open one abstract (`opened_by`, `max_opens` in the author's view). A reader's own block does
   not change an invitation they already hold (that would tell them who wrote it); it counts from the next pairing.
4. **Reading**: the invitation holds no text. `POST /reads/{id}/open {ack_confidentiality: true}` starts 60 server-side seconds.
   `GET /reads/{id}` gives the text back after a reload only while they run. `POST /reads/{id}/answer` works from the end of
   the 60 seconds until 30 minutes after opening. `POST .../decline {never_again}` asks someone else.
5. **Side by side**: `GET /submissions/{id}` has the abstract, each reading ("Reader N", never who), the abstract's words each reader
   used or missed, and the ones nobody mentioned. `POST .../compare` writes a comparison: AI if the author allows it and only from
   readings whose readers allow it too, else a word check. `POST .../ai-reader` adds a labelled AI reader (opt-in, 2 at most).
6. **Thanks** `POST /readings/{id}/helpful`: an assist (which shows the reader's name) only if the reader agreed (`thanks_ok`);
   otherwise the reader is told anonymously that it helped.
7. **Reports**: `POST /reads/{id}/report` (abstract), `POST /readings/{id}/report` (reading; it disappears and earns nothing).
   Moderators get the text and the account; the pair never meets again.

Limits: 3 submissions a day (deleting does not reset it), 5 opens a day, 3 open invitations per reader, 20 AI requests and
10 reports a day. Unpublished text goes to a model only as `confidential`. Every change takes the abstract's row lock first, so nothing
is added beside its deletion. Nothing can stop a reader photographing the screen; the notice says so plainly.

## Events, jobs, api.py
Notifies `coldread.invited`, `.reading`, `.helpful`. Job `coldread.maintenance` (hourly; also `POST /maintenance`, admin): expires
invitations after 3 days and unanswered reads after 30 minutes, stops asking after 14 days, invites replacements.
`GET /staff/outcomes`: counts only. `export_user_data`, `delete_user_data` (an author's abstracts and readings go; a reader's
readings stay with the author without any link to the person). Consumes `user.deleted`.

## Not built
Ranking readers by similarity. The AI comparison is untested with a real model. Abstracts stay until their author deletes them.

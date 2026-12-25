# coopmodel

Research groups pool data under joint control and co-own the resulting model. **This is an agreement between member groups, not a
legal entity, and needs legal review before use.** Not legal advice. Agora holds no data, trains nothing and moves no money.

Feature flag: `AGORA_FLAG_COOPMODEL=1` (default off; routes return 404 `{"detail": "feature not enabled"}`, votes and rounds do nothing).

## Who may do what (`access.py`)
- **Representative**: one adult person per member group, chosen by that group's admins; acts and votes for it. A person holds one seat per co-op.
- **Admin of a member group**: reads everything, adds and withdraws the group's data, chooses the representative, gives notice.
- **Other members of a member group**: the summary in `GET /coops/mine` only.
- Everyone else, former members and AI agents: 404, the same answer as for a co-op that does not exist. A blocked applicant gets it too.
- The council `Group` (kind `coop`) is where votes run. It has no admins, so nobody alone can remove a representative or change its voting
  rules. Someone added to it who is no representative sees nothing here and their vote does not count.

Every change takes the row lock on the co-op first (`lock_coop`). `exits.settle` then brings it in line with the groups as they are now: closed
groups are out, notice that ran out ends, a representative who left their group or the council leaves an empty seat (the group's admins are
told). It runs on every read of a co-op, on events and hourly, so nothing depends on one event having been heard.

## Joining
Invite (a person you are connected to or share a group with; 30 days) -> they read the rulebook and apply with a group they run -> `admit_member` vote.
Invitations name member groups only when those are listed publicly. An application names the rulebook version it agreed to; if the
rulebook changes meanwhile they must apply again. Refused, withdrawn and former members can apply again.

## Data (`data.py`)
An entry is a name, a short description (`rights` is required), a SHA-256 and a size in records. The data never reaches Agora. Because sizes decide
shares (and votes, if the rulebook says so), **another member group must check an entry before it counts** (`pending -> active | rejected`; with one
member group there is nobody to ask). A file is listed once per co-op. Withdrawing takes it out of an approved round; a round whose result is
already recorded keeps it on record.

## Votes (`votes.py`)
`POST /coops/{id}/proposals` checks the whole request, opens a `governance` vote and freezes voters, units, terms and, for a round, the data.
Actions: `admit_member`, `start_round`, `release_model`, `license_outsider`, `end_license`, `distribute_revenue`, `change_rulebook`, `dissolve` (the last two need a yes from
every member group). Vote through `/v1/governance/proposals/{id}/vote`. Governance counts one representative, one vote; before anything happens the module
counts again by group (quorum too), by frozen units when `voting_weights=contribution` (groups without checked data then weigh nothing; while
nobody has data all weigh the same). Both counts must pass. A vote runs once; if it cannot be carried out everything is undone and the reason
is shown (`not_applied`). A vote opened around this module does nothing.

## Rounds (`rounds.py`) and where they run (`location.py`)
`planned -> done | reported -> done`, `reported -> planned` (sent back), `-> cancelled`. One open round at a time. Agora never starts a training job:

| kind | through | what happens | evidence that finishes the round |
|---|---|---|---|
| `workspace` | `workspaces.api` | members train on the server of the group that proposed the round | a second group with data in the round computes the same fingerprint |
| `neutral_ground` | `neutralground.api` | a session is proposed between the two groups (exactly two) | an output both groups signed off |
| `ftlab` | `ftlabs.api` | the lab's staff train in the agreed engagement | a finished lab job that recorded the file |

Without one of these the co-op says "No training location is set up" and no vote or round can be opened. There is no fallback: `FakeTrainingLocation` is for tests, nothing
selects it, and production refuses both to install and to use it. Stand-in providers behind the real features are refused in production and mark a
round and its model `simulated` elsewhere. Only a group with data in the round records a result. A co-op with one group is marked `single_group`: nobody else checked.
Production start also refuses this flag unless `coopmodel` is in `AGORA_ALLOW_FAKE_PROVIDERS` (`core/config.py`).

## Shares and money (`calc.py`, integers only)
A version's shares are basis points that sum to exactly 10000 (largest remainder, deterministic), from the round's units or equal. Release freezes licence
and reserve for that version and records it in `ipregistry` for the council (retry: `POST /versions/{id}/register`). `distribute_revenue` stores a **statement**: reserve
plus one line per group, adding up exactly. No payout happens here.

## Leaving (`exits.py`)
Notice (`exit.notice_days`): the group's data is out at once, its seat ends when the notice does; `stay` takes it back. Released versions keep its share unless
`retain_released_shares=false`; unreleased ones are always shared out again; one made from its data alone is `withdrawn`. `data_policy=purge_request` asks each remaining group to
confirm that it deleted its copies (a promise; Agora cannot check). A group that left sees its shares, income lines and deletion answers in
`GET /shares/mine`. The last group leaving, or `dissolve`, closes the co-op; it stays readable.

## Routes (`/v1/coopmodel`; changes need an adult human; lists take `limit`, `offset`)
`POST /coops`, `GET /coops/mine`, `GET /coops/{id}` (with `todo`), `POST /coops/{id}/leave|stay|representative`, `GET /shares/mine`;
`POST|GET /coops/{id}/invites`, `GET /invites/mine`, `POST /invites/{id}/end`, `POST|GET /coops/{id}/applications`, `GET /applications/mine`, `POST /applications/{id}/withdraw`;
`POST /coops/{id}/proposals`, `GET /coops/{id}/decisions`, `POST /coops/{id}/decisions/{did}/withdraw`;
`POST|GET /coops/{id}/contributions`, `POST /contributions/{id}/check|withdraw`, `GET /coops/{id}/purges`, `POST /purges/{id}/confirm`;
`GET /coops/{id}/locations`, `GET /coops/{id}/rounds`, `POST /rounds/{id}/complete|confirm|reopen|cancel`, `GET /coops/{id}/versions`, `POST /versions/{id}/register`;
`GET /coops/{id}/licenses`, `POST /coops/{id}/revenue/preview`, `GET /coops/{id}/statements`.

`api.py`: `ownership(db, version_id)`, `revenue_statement(db, version_id, amount_minor)`, `export_user_data`, `delete_user_data`; job `coopmodel.finish_due` (hourly).
Events: publishes `coopmodel.member_admitted|released|member_left`; consumes `user.deleted`, `group.member_left`, `group.archived`, `governance.vote_closed`. Notifications: `coopmodel.*`.
Alerts link to the part of the co-op where they are dealt with (`access.tell`). A taken-back vote is closed in governance too. Limits: `governance.models` is read for votes. `tests/coopmodel/test_concurrency.py` needs Postgres.

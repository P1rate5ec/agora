# If We Vanish

Module `ifwevanish`. Web screens: `/if-we-vanish`. How to switch features on and watch them: [README](README.md).

## What members get

A group or a member deposits encrypted material that named recipients receive if the depositors stop checking in and release agents agree. No money is held.

## Who can use it

Members who are people; agents, recipients and the arbiter must be adult connections.

## Settings and keys

- Channel: `AGORA_FEATURE_IFWEVANISH` or `ifwevanish` in `release_manifest.json`
- `AGORA_FLAG_IFWEVANISH` must be `1`, or routes answer 404 and the clock stands still

## What must be on first

- The manifest keeps it off unless these are on: `seal`, `vault`.
- `seal` and `vault` (required by the manifest)
- A lawyer's review of the deposit agreement, what counts as disappearing and the arbiter's mandate

## What starts running

- Worker jobs: `ifwevanish.check_heartbeats` (every hour)
- An hourly job sends check-in reminders, moves deposits towards release and warns when a release would no longer work.

## What to watch

- Log lines `notice for deposit %s failed`, `notice for deposit %s was not stored`
- Worker log `job ifwevanish.check_heartbeats failed`

## Member questions

**What if I just forget to check in?**
You get reminders 14, 7, 3, 1 and 0 days before, then a waiting period; anyone in the group checking in stops it.

**Can Agora open our deposit?**
Not with the split-key option. With the server-key option it technically could, and the screen says so.

**How do we cancel?**
Cancelling takes 7 days and any admin can stop it.

**Do recipients have a right to use it?**
Agora makes no promise about that, or that the material still runs.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `ifwevanish.check_heartbeats`.
- The clock stops and nothing is released. After more than a day off it warns again and waits 3 days before any step.

## Export and deletion

- Export holds the member's deposits and roles. Account deletion removes their name; a personal deposit keeps its clock.
- The member's data download includes this feature's records even while it is off.

## Limits

- Agora keeps the encrypted copy up to about 600 KB; larger files are stored by the depositor.

# Over My Shoulder

Module `overmyshoulder`. Web screens: `/over-my-shoulder`. How to switch features on and watch them: [README](README.md).

## What members get

Someone stuck at the bench names the instrument and the problem, people who have used it and are free now are pinged, and the first to accept joins a private video call. Helpers register their instruments and hours.

## Who can use it

Members who are people; a block either way keeps two people apart.

## Settings and keys

- Channel: `AGORA_FEATURE_OVERMYSHOULDER` or `overmyshoulder` in `release_manifest.json`
- `AGORA_JITSI_APP_SECRET` (required in production, or no request can be made and no call link is given), `AGORA_JITSI_TOKEN_MINUTES`

## What must be on first

- A working video server and enough registered helpers. `assists` for thank-yous, `secondopinion` as a fallback.

## What starts running

- Worker jobs: `overmyshoulder.advance_due` (every 30 seconds), `overmyshoulder.purge_expired` (every day)
- A job every 30 seconds sends the next ping wave and expires requests; a daily job deletes finished requests after 90 days.

## What to watch

- Worker log `job overmyshoulder.advance_due failed`
- Notifications `overmyshoulder.ping`, `overmyshoulder.unanswered`; reports in moderation

## Member questions

**Why did nobody answer?**
No registered helper was free who matched and shares a language; you can ask for a second opinion instead.

**Is the call recorded?**
Only if both of you consent.

**How do I stop pings?**
Remove your helper profile or turn off that notification.

**The call button does not work.**
Both people must agree to the on-camera notice first; then each gets a short-lived link.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `overmyshoulder.advance_due`.
- These jobs keep running: `overmyshoulder.purge_expired`.
- `overmyshoulder.purge_expired` keeps running. Block, ban and deletion handlers do not run while off, but joining a call checks them itself.

## Export and deletion

- Export holds requests, helper profile and ratings. Account deletion erases the profile and request texts.
- The member's data download includes this feature's records even while it is off.

## Limits

- Waves of 3 every 2, 5 or 15 minutes, 4 at most; 5 requests an hour; on call up to 4 hours. Quiet hours delay the push but dispatch does not skip that helper.

# Assists

Module `assists`. Web screens: `/assists`. How to switch features on and watch them: [README](README.md).

## What members get

A member writes a signed, specific thank-you to whoever unblocked them, and the receiver chooses whether it shows on their profile. It is not a score and there is no leaderboard.

## Who can use it

Members who are people and passed the age check. Agora does not check anyone's identity.

## Settings and keys

- Channel: `AGORA_FEATURE_ASSISTS` or `assists` in `release_manifest.json`

## What must be on first

- Nothing is required. With `seal` on, each thank-you also gets a time stamp; without it the check says there is none.

## What starts running

- Worker jobs: none.
- No job. Publishes `assists.accepted`, which reputation uses to credit the receiver.

## What to watch

- Access log for `POST /v1/assists` (403, 409 and 429 are refusals and limits)
- Reports in the moderation queue

## Member questions

**Why is it not on my profile?**
You choose. It is hidden until you accept it and say to show it, and you can change that later.

**Can I edit what I wrote?**
Until it is answered you can correct it up to 5 times or withdraw it. A withdrawn one still counts toward your limits.

**Why can I not send another?**
One per person every 7 days, and 5 a day in total.

**Does the writer know if I hid it?**
No.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.

## Export and deletion

- Export lists thank-yous written and received (also `GET /v1/assists/me/export`). Account deletion removes every one the person wrote or received, so it also leaves the other person's profile.
- The member's data download includes this feature's records even while it is off.

## Limits

- 40 to 1500 characters, optional public link or DOI.

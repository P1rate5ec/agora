# Workspaces

Module `workspaces`. Web screens: `/workspaces`. How to switch features on and watch them: [README](README.md).

## What members get

A group rents its own private server in a country it picks, keeps the keys, and pays from the group wallet. Nothing real is provisioned by default: the provider is a stand-in.

## Who can use it

Group members use it; group admins create, fund, end and manage keys.

## Settings and keys

- Channel: `AGORA_FEATURE_WORKSPACES` or `workspaces` in `release_manifest.json`
- `AGORA_WORKSPACES_ENABLE_REAL_PROVIDER` = `1` with `AGORA_WORKSPACES_VULTR_API_KEY`
- `AGORA_MESH_PROVIDER` (`headscale`), `AGORA_HEADSCALE_URL`, `AGORA_HEADSCALE_API_KEY`, `AGORA_HEADSCALE_PUBLIC_URL`, `AGORA_MESH_DOMAIN`, `AGORA_WORKSPACES_ACCESS`
- `AGORA_FLAG_WORKSPACE_STORAGE` with `AGORA_WORKSPACE_S3_ENDPOINT`, `AGORA_WORKSPACE_S3_PUBLIC_ENDPOINT`, `AGORA_WORKSPACE_S3_ACCESS_KEY`, `AGORA_WORKSPACE_S3_SECRET_KEY`, `AGORA_WORKSPACE_S3_REGION`
- `AGORA_FLAG_OWN_SERVER`, `AGORA_FLAG_OWN_SERVER_FEE`, `AGORA_FLAG_WORKSPACE_SPONSORS` (each off unless `1`; legal review first)

## What must be on first

- A provider account, a private network server, object storage for files, and `payments` with the payment gate to charge wallets
- Staff for the attention list and manual providers

## What starts running

- Worker jobs: `workspaces.finish_ended` (every 5 minutes), `workspaces.tick` (every minute)
- A job every minute provisions, charges, pauses and wipes servers; this can spend real money once the real provider is on. Another finishes ended work every 5 minutes.

## What to watch

- Staff tab "Servers" on /feature-queues; "Jobs" tab "Workspaces: advance" and "Workspaces: network rules"
- Log lines `workspace %s create failed`, `wipe not finished`, `private network not reachable`, `device %s not cut off yet`
- Worker log `job workspaces.tick failed`, `job workspaces.finish_ended failed`

## Member questions

**Who holds the keys?**
Your admins. The disk passphrase is made on the server and never sent to Agora.

**We could not pay. Is our data gone?**
No. After a grace period (14 days) the server is snapshotted and paused; it resumes when the wallet covers a month.

**It did not unlock after a restart.**
An admin runs the unlock command; the passphrase is not stored on disk.

**How do we delete everything?**
End the workspace after a vote; the server and snapshots are wiped.

## Switching off

- Set the channel back to `off` and restart the API and the worker. Its addresses answer 404 and its data stays.
- Event handlers stop, except account lifecycle events (deletion, bans); queued side effects are held, not dropped.
- These jobs stop: `workspaces.tick`.
- These jobs keep running: `workspaces.finish_ended`.
- Rented servers keep running and costing money at the provider while it is off, with no charges or wipes from Agora (only `workspaces.finish_ended` continues). End workspaces first.

## Export and deletion

- Export holds the member's part. Account deletion removes devices, keys and cost shares; the server belongs to the group.
- The member's data download includes this feature's records even while it is off.

## Limits

- One live workspace per group. The Vultr client has never run against the live API.

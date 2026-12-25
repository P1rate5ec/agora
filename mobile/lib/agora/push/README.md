# Phone notifications (`lib/agora/push/`)

Two separate paths can reach the phone. Each is off in a build that has no values for it, and each says so.

| Path | What it brings | Who sends | The build needs |
|---|---|---|---|
| **1. Agora's own** | Requests, feed, groups, answers, private chat messages and mentions | Agora's worker (`services/agora/modules/notifications`) straight to Apple (APNs) or Google (FCM) | `AGORA_FIREBASE_*` |
| **2. The chat server's** | Every chat message the member's chat settings ask for, with a banner that opens the message | The chat server, through a relay that holds Agora's Apple and Google keys | `AGORA_FIREBASE_*` and `AGORA_PUSH_RELAY_PUBLIC_KEY` |

Path 1 is the one to set up first. Path 2 also needs a relay with the endpoints listed below. With both on, a private
message or a mention would be announced twice, so choose one of them for `chat.message` before turning path 2 on.

Nothing here has run on a device yet. The tests use fakes.

## What the app does without the values

- No `AGORA_FIREBASE_*`: Firebase never starts, the phone asks for no permission and registers nothing, and
  Settings > Notifications says that push is not set up on this phone. In-app notifications and e-mail work.
- No `AGORA_PUSH_RELAY_PUBLIC_KEY`, or one that is not a 32-byte key: the phone registers nothing with the chat server
  (no token, no key, no device record) and debug builds log why. Path 1 is unaffected.
- The upstream app's own Firebase project and relay key are not in the code. `test/model/push_device_test.dart` and
  `test/notifications/receive_test.dart` check both cases.

## Build values (all public, none is a secret)

| `--dart-define` | From |
|---|---|
| `AGORA_FIREBASE_PROJECT_ID`, `AGORA_FIREBASE_SENDER_ID`, `AGORA_FIREBASE_API_KEY` | Agora's Firebase project > Project settings |
| `AGORA_FIREBASE_IOS_APP_ID` | the iOS app in that project (same bundle id as the build) |
| `AGORA_FIREBASE_ANDROID_APP_ID` | the Android app in that project (same application id) |
| `AGORA_PUSH_RELAY_PUBLIC_KEY` | the relay's X25519 public key, 32 bytes in base64 (44 characters) |

`ios-testflight/build-ios.sh` takes the iPhone ones from `agora-ios.env`. On iOS Firebase only asks for permission and
hands over Apple's device token; it delivers nothing, so no Apple key has to be uploaded to Firebase.

## Path 1: server settings

Set these on the worker and the API (`services/agora/modules/notifications/README.md`):

- Apple: at developer.apple.com > Keys, make a key with **Apple Push Notifications service** and download its `.p8`
  once. `AGORA_APNS_KEY_PATH` (the file on the server), `AGORA_APNS_KEY_ID`, `AGORA_APNS_TEAM_ID`,
  `AGORA_APNS_TOPIC` (the app's bundle id). `AGORA_APNS_SANDBOX=1` only for builds run from Xcode; TestFlight and the
  App Store use the production service. The bundle id needs the Push Notifications capability.
- Google: Firebase > Project settings > Service accounts > new private key. `AGORA_FCM_SERVICE_ACCOUNT` (the file).

Both files are secrets: they live on the server only, never in this repository, the app or a build log.

The app: `PushService.start()` after sign-in sends the platform token to `POST /v1/notifications/devices`
(iOS: the APNs token, Android: the FCM token), again when it changes; `stop()` (sign-out, account deletion) removes it.
On iOS Apple delivers these itself, so firebase_messaging never reports a tap on them: the app's own delegate does
(`NotificationOpenService.agoraTap`). A push carries a title, `kind` and `item_id`; a tap becomes a `PushTap` and opens the exact chat, message or screen
(`links.dart`, `chat/open_chat.dart`).

## Path 2: the chat server and its relay

Chat server settings (version 12):

- `ZULIP_SERVICE_PUSH_NOTIFICATIONS = True`
- `ZULIP_SERVICES_URL = "https://<relay host>"`. The server replaces the path with `/api/v1/remotes/...`, so the relay
  needs a host name of its own; it cannot sit below a path of the API.
- `ZULIP_SERVICE_SUBMIT_USAGE_STATISTICS = False` (it turns itself on with push otherwise).

The relay then has to offer, with basic authentication (server id and server key):

| Endpoint under `/api/v1/remotes/` | For |
|---|---|
| `server/register`, `server/analytics/status`, `server/analytics`, `server/billing` | the server signs up and checks that push is allowed |
| `push/e2ee/register` | a phone's sealed registration |
| `push/e2ee/notify` | an encrypted notification for a list of devices |

The phone seals `{token_kind, token, timestamp, ios_app_id}` to the relay's public key (libsodium sealed box), so the
chat server never sees the token. The relay opens it with the private half, checks that the token id is
base64(first 8 bytes of SHA-256(token)) and that the timestamp is fresh, and keeps the token. The notification text is
encrypted for the phone; on iOS `ios/NotificationService` opens it.

`POST /v1/notifications/relay/zulip` implements the older unencrypted request only. It does not serve this app's
registration, so leave `AGORA_PUSH_RELAY_PUBLIC_KEY` empty until a relay with the endpoints above runs.

The key pair is made on the relay's server (`nacl.public.PrivateKey.generate()`); only the public half goes in a build.
Changing it means a new app build, so keep the private half backed up with the server's other secrets.

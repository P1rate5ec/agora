# Agora layer of the mobile app (`lib/agora/`)

One Flutter app for iPhone and Android: Zulip's Flutter app (forked, see `../../UPSTREAM.md`) plus Agora screens.
All Agora code lives here and in `test/agora/`; upstream files are touched only as listed in `UPSTREAM.md`.

Status (2026-12-25): compiles, `flutter analyze` clean, all tests in `test/agora` pass
(Flutter `main` at the commit pinned in `pubspec.yaml`). Never run on a device or simulator, and never pointed
at a live backend, Keycloak, Zulip, Mastodon, APNs or FCM; all tests use fakes.

## Layout

| Path | What |
|---|---|
| `app.dart` | `AgoraApp` (root, wired from `lib/main.dart`) and `AgoraGate` (one-time age check, then the profile steps while the server says `needs_onboarding`, then the shell; Finish and "I'll finish this later" always lead into the app) |
| `shell.dart` | `AgoraShell`: bottom navigation Home / Discover / Questions / Chats / Notifications / Profile. Chats hosts `ZulipApp` without a bottom bar of its own; tabs are kept alive in an `IndexedStack` |
| `config.dart` | `AgoraConfig.fromEnvironment()` from `--dart-define`s |
| `theme.dart` | `AgoraBrand`: name and placeholder palette (no store ids or icons changed) |
| `auth/token_provider.dart` | `TokenProvider`, `DevTokenProvider`, `KeycloakTokenProvider` (refresh grant + code exchange) |
| `api/json_http.dart` | `JsonHttp` (bearer auth, one retry after 401, `AgoraApiException`), tolerant JSON readers |
| `api/agora_models.dart`, `api/agora_client.dart` | Typed models and `AgoraClient` for our FastAPI services |
| `api/mastodon.dart` | `MastodonClient` + models, written from docs.joinmastodon.org (not from Mastodon's GPL apps) |
| `notifications_merge.dart` | `mergeNotifications()`: our list + Mastodon's, newest first |
| `services.dart` | `AgoraServices` (clients) and the `AgoraScope` inherited widget |
| `screens/` | `home_feed.dart` (Report/Block on every post), `discover.dart`, `requests.dart` (incoming/sent/interviews, Jitsi, open chat, private fit rating), `notifications.dart`, `profile.dart` (Block/Report, Assists), `onboarding.dart` (starts from the saved profile, sends only changes) with `age_step.dart` and `invite_step.dart` (invite, closed door and terms, sent with the date of birth), `match_questions.dart`, `recognition.dart`, `groups.dart` (list, members, AI policy, bots, assistant ask/summarise, Second Opinion), `settings.dart` (visibility per field, AI opt-in, notification prefs, export, delete account, sign out), `policy.dart` (community rules + safety contact, App Store 1.2), `about.dart` (Apache 2.0 Zulip notice, licenses) |
| `auth/` | `token_provider.dart`, `oidc_browser.dart` (flutter_appauth), `token_store.dart` (flutter_secure_storage), `sign_in_screen.dart`; see `auth/README.md` for how Zulip and Mastodon sessions follow from the same login |
| `chat/` | `open_chat.dart` (open one exact chat), `chat_host.dart` (what the chat screens ask of Agora: title, report, block, About), `chat_people.dart` (which member is the person in a chat) |
| `push/` | `PushService` (device registration, taps -> tab); `push/README.md`: the two notification paths, the values a build needs and the server settings |
| `api/mvp_models.dart` | Interview, GroupMember, GroupBot, AssistantAnswer, ModerationPolicy, AgentSettings, NotificationPrefs |
| `features/` | `features_client.dart` (typed client for overmyshoulder, secondopinion, missingpiece, matching/collision, assists, frontdesk, coldread, vault), `oms_screen.dart`/`oms_card.dart`/`oms_helper_screen.dart` (Over My Shoulder: pings, requests, session actions, rating, helper hours, history), `features_hub.dart` (Tools screen: Collision card, Second Opinion, Missing Piece, Cold Read with 60 s timer, Front Desk answers, AssistsBadge), `vault_screen.dart` |
| `features/` | `features_client.dart` (overmyshoulder, matching/collision, assists, vault, and the way to the six clients below), `features_hub.dart` (Tools screen, Collision card, Over My Shoulder, AssistsBadge), one `*_api.dart` and its screens for each larger tool (see "The larger tools"), `feature_parts.dart` and `feature_forms.dart` (paged list, panels, tags, form pages they share), `vault_screen.dart` |
| `vault/` | `vault_crypto.dart` (`agora-vault/v1`: X25519 + HKDF-SHA256 + AES-256-GCM with the `cryptography` package, byte-exact against `test/agora/fixtures/vault_v1.json` from the Python reference), `vault_keys.dart` (identity seed, earlier keys and a recovery request's temporary key in secure storage), `vault_key_file.dart` (backup file shared with the web), `vault_recovery.dart` (recovery key, trusted contacts), `vault_content.dart` (notes, files, proof files), `vault_api.dart`, and the screens in `screens/` |
| `securemsg/` | Secure messages (module `securemsg`, behind its launch switch): `openpgp/` (keys, messages and signatures), the client logic, and `ui/` (screens). See "Secure messages" below |
| `widgets/safety_menu.dart` | `SafetyMenu`, `reportContent`, `confirmBlock` |
| `widgets/report_content.dart` | `ReportContent('<module>:<key>', id, 'this note')`: the Report button for anything a member wrote; the server reads the words and their writer itself. `test/agora/report_content_test.dart` fails when the server names something no phone screen can report |
| `notif_kinds.g.dart`, `notif_words.dart` | What each kind of notification is about: feature, category, icon and switch, generated from the server's table by `scripts/notification_kinds.py` (never edited by hand), and the words for them. `test/agora/notif_kinds_test.dart` keeps every kind named, drawn and leading somewhere |
| `widgets/loader.dart` | Future loader with retry and pull-to-refresh |
| `social/` | Tickles, Settle It, Surveys & polls, Startups & business, each shown only when the server lists the module: see `social/README.md` |

## Tabs (spec: "How the apps deliver it as one experience")

| Tab | Backend | Screen |
|---|---|---|
| Home | Our `/v1/feed` for everything (Agora filters blocks, mutes and muted words; never the engine timeline directly, audit N18); not connected: `POST /v1/account/feed/link` | `HomeFeedScreen`, `PostThreadScreen`, `ComposePostScreen` |
| Discover | Our API: suggestion cards (swipe right = save, left = skip, Connect = request with a note, "why you match", shared methods/topics, cross-field badge); Requests sub-tab (accept/decline/withdraw) | `DiscoverScreen`, `RequestsScreen` |
| Questions | Our `/v1/questions` (`api/questions.dart`, `AgoraClient.questions`): list (search, scope, sort Hot/New/Top/Controversial/Unanswered with time window; community rail from `GET /questions/communities`: own approved ones first, then popular; picking one filters with `c=` and shows its header: name, `a/<slug>`, description, members, Join/Leave, "You are an admin" note with the ban list, expandable rules; `a/<slug>` and rank flair on cards), "Request a community" form (address, name, description, rules, up to 3 fields; Agora staff review every community before it goes live; own pending/rejected requests with staff's note), question page (votes, follow, accepted answer pinned, nested replies that collapse by header or thread line, comment sort, answer/reply boxes, edit/delete/report; with `can.moderate` a community admin menu on the question and each post: Remove/Restore with reason, "Ban from a/<slug>"; only the post id is sent, so anonymous writers stay anonymous), ask form (optional community from joined/run ones with its rules, fields, tags, similar questions while typing). Admins get Manage (`questions_community_manage.dart`); staff approval is web-only. Launch core: not gated by launch features. Pushes `questions.*` open this tab | `QuestionsScreen`, `QuestionDetailScreen`, `AskQuestionScreen`, `RequestCommunityScreen`, `CommunityHeader`, `CommunityBansScreen` (`screens/questions*.dart`) |
| Chats | Zulip API, via Zulip's own UI: Inbox, Channels and Direct messages as tabs on top; Search, Combined feed and Menu in the app bar. Hold a message to report it or block its sender | `ZulipApp` (upstream) in `AgoraChatHost` |
| Notifications | Our `GET /v1/notifications` (server-merged); if it has no Mastodon rows, Mastodon's `GET /api/v1/notifications` is merged client-side | `NotificationsScreen` |
| Profile | Our API: own profile view/edit; other people's profiles with Block and Report | `ProfileScreen`, `EditProfileScreen` |

App bar on Agora tabs: Groups, Tools (phone-first features), Settings.

## Running

```sh
flutter run --dart-define=AGORA_API_URL=http://10.0.2.2:8000 \
  --dart-define=AGORA_MASTODON_URL=http://10.0.2.2:3000 \
  --dart-define=AGORA_AUTH_MODE=dev --dart-define=AGORA_DEV_TOKEN=<dev token>
```
`AGORA_AUTH_MODE=oidc` plus `AGORA_OIDC_ISSUER` / `AGORA_OIDC_CLIENT_ID` selects Keycloak. Zulip login inside the
Chats tab is still Zulip's own flow (server URL + auth); pointing it at Keycloak is Zulip-server config.

Tests: `flutter test test/agora` (from `mobile/`). Analyzer: `flutter analyze lib/agora test/agora`.

## Agora API routes used (all under `/v1`, read from `services/agora/modules/*/router.py` on 2026-12-05)

- account: `GET /account/me`, `POST /account/confirm-age`, `POST /account/export`, `DELETE /account/me`
- profile: `GET /profile/taxonomy`, `GET|PATCH /profile/me`, `GET|PUT /profile/onboarding`, `POST /profile/onboarding/finish|later`, `GET /profile/{user_id}`
- matching: `GET /matching/suggestions?limit=`, `POST /matching/suggestions/{id}/save|skip`, `GET /matching/saved`; optional, shown only when the server offers them (`api/matching.dart`): `GET /matching/colleagues`, `GET|PUT /matching/answers`, `GET|PUT /matching/overlap`, `GET|PUT /matching/recognition`
- feed extras: `POST|DELETE /feed/posts/{id}/feedback`, `GET /feed/suggestions`, `GET /feed/following`
- requests: `POST /requests`, `GET /requests/incoming|outgoing|connections`, `POST /requests/{id}/accept|decline|withdraw`,
  `POST /requests/interviews/{id}/rate`
- notifications: `GET /notifications`, `GET /notifications/unread-count`, `POST /notifications/read-all`,
  `POST /notifications/{id}/read`, `POST /notifications/devices`
- groups: `GET|POST /groups`, `GET /groups/{id}`, `POST /groups/{id}/leave`, `GET /groups/invites/mine`,
  `POST /groups/invites/{id}/accept|decline`
- moderation: `POST|DELETE /moderation/blocks/{user_id}`, `POST /moderation/reports`
- feed: `POST /feed/follow/{user_id}`, `POST /feed/posts/{status_id}/discuss`
- wave 2: `DELETE /requests/connections/{id}`; `GET|PUT /notifications/preferences`, `DELETE /notifications/devices?token=`;
  `GET /groups/{id}/members`, `PUT /groups/{id}/ai-policy`; `GET /bots/groups/{id}`; `POST /agents/groups/{id}/ask`
  (summarise = text `summarize`), `GET|PUT /agents/settings`; `GET /moderation/policy`, `GET /moderation/blocks`;
  `overmyshoulder`: `POST /requests`, `GET /requests/mine`, `GET /pings`, `POST /helper/on-call`, helper profile, `/helped`, per-request actions,
  `POST /requests/{id}/accept|decline`, `GET /requests/{id}/session`; `matching`: `GET /collision/current`, `POST /collision/opt-in|opt-out`;
  `assists`: `GET /user/{id}`; `vault`: everything in `vault/vault_api.dart` (keys, entries, shares, proofs, recovery)

## Added 2026-12-19 (launch core the phone lacked)

- `api/care.dart` (`AgoraClient.care`): `GET /search`; `GET /moderation/blocks`, `DELETE /moderation/blocks/{id}`,
  `GET|POST /moderation/muted-words`, `DELETE /moderation/muted-words/{id}`, `GET /moderation/reports/mine`,
  `GET /moderation/me/actions`, `POST /moderation/actions/{id}/appeal`; `GET /security/sessions`,
  `DELETE /security/sessions/{id}`; `GET|POST /support/tickets`, `GET /support/tickets/{id}`,
  `POST /support/tickets/{id}/reply|close`; `GET /groups/explore`, `POST /groups/{id}/join-requests`.
- Screens: `screens/search.dart` (app bar, every Agora tab), `screens/safety.dart` (Settings > Safety: blocked,
  muted words, my reports, decisions and one appeal each; `SessionsScreen`: where you are signed in),
  `screens/support.dart` (Settings > Help and support: website Help/Terms/Privacy/Rules links from
  `--dart-define=AGORA_WEB_URL`, hidden when unset; tickets), `screens/find_groups.dart` (public groups, ask to join,
  new group), group invitations on Groups, `screens/account_paused.dart` (the gate shows it for an account that is
  switched off, set for deletion or paused, with "Keep my account": `POST /account/me/cancel-deletion` or
  `/account/reactivate`).
- Delete account now tells the truth: the server switches the account off and deletes it after 30 days
  (`DELETE /account/me`); the phone signs out and keeps the vault key, so keeping the account keeps the vault.
- Requests: decline takes an optional note (`note`, `share_note`); the Interviews list reads
  `GET /requests/interviews` (any device), falling back to the on-device list.
- Vault: new entries seal the salted commitment `hmac-sha256-salted/v2` (same vector as the server and web tests);
  entries from older builds still verify and are marked as sealed with the older method.
- Community rules no longer state an age (only the Terms and Privacy pages do); the one-time age step still does.
- Notification settings say when push is not set up on this phone.

## Added 2026-12-23 (the rest of the launch core)

- `api/account_controls.dart` (`AgoraClient.controls`), `auth/reauth.dart`, `screens/security.dart`: sign-in methods,
  known devices, two-step sign-in and recovery codes. Set-up always runs on the sign-in server's own page in the system
  browser (`TokenProvider.runSetUp`, `kc_action`); the app never asks for a password or code. A different member coming
  back from the browser is signed out.
- `screens/privacy.dart` (search, e-mail, search engines, online status, read receipts, who sees each field),
  `screens/notification_settings.dart` (pause, quiet hours with times and time zone, e-mail, lock-screen text, test),
  `screens/safety_people.dart` (mute, restrict, who may contact you, filtered requests).
- `api/group_admin.dart` (`AgoraClient.groupAdmin`), `screens/group_*.dart`: manage a group (name, who can find it,
  members and admins, removal and bans, join requests and interviews, invitations, invite links, AI policy when agents
  are on, archive, leave, share an update).
- `chat/open_chat.dart`, `links.dart`: push taps, notification rows and "Open the chat" open the exact conversation,
  topic and message, or the exact screen. The push payload carries only the item's id; the phone asks the server for it.
- `screens/questions_community_manage.dart`: edit a community (waits for staff), admins, bans. Saved questions.
- `api/feed.dart` (`AgoraClient.feed`), `widgets/post_tile.dart`, `widgets/post_list.dart`, `screens/compose_post.dart`,
  `screens/post_thread.dart`, `screens/feed_settings.dart`: the feed acts only through `/v1/feed` (like, repost, save,
  reply, delete, photos with descriptions, content warnings, audience, conversation, For you, a member's posts). Only
  blocking an account from outside Agora still uses the member's feed token.

### Settings, photos, avatars and links

- `screens/notification_settings.dart`: "E-mail at once" for each kind the server lists in `email_kinds`, and the mail
  language. A server that lacks them shows nothing new.
- `widgets/terms_notice.dart`: one notice when the Terms or the Privacy policy changed. It never blocks. "Not now" hides
  it until the app starts again. Needs `AGORA_WEB_URL`, because the texts live on the web app.
- `photos/photos.dart`: photos are made small on the phone, below the API's 1 MiB body limit; one that already
  fits is sent as it is, and the server removes the hidden data from both. An animated GIF is never silently frozen:
  the member is told.
- `api/avatars.dart`, `widgets/avatar_art.dart`, `widgets/member_avatar.dart`, `screens/avatar_builder.dart`,
  `screens/avatar_photo.dart`: the drawn avatar and the profile photo. Pictures are kept in memory only.
- `screens/group_limit.dart`: how many members a group may have. `screens/contact_signed_out.dart`: "Can't sign in?".
- `widgets/match_answers.dart`: the matching questions, also an optional page of onboarding when the server offers them.

### Links that open the app

`app_links.dart` accepts `https://<web>/invite#code=...` and a group join link, only for the address in `AGORA_WEB_URL`.
The invite code is kept in secure storage for up to two days, until sign-up uses it; a group link is kept in memory.
Joining a group always waits for the member's tap. Android and iOS open the app only when the build has
`AGORA_WEB_URL` and the web app serves its two association files; see "Links that open the phone app" in
`docs/RUNBOOK.md`.

### Accessibility

`test/agora/accessibility_test.dart` opens every Agora screen in dark and light and checks Flutter's guidelines
(labelled tap targets, 48 dp, contrast), and opens every screen at twice the text size on a 360 px phone.
**A new screen must be added there.** For small links in running text use `SmallTap` from `widgets/parts.dart`.

## Stubbed / open (`// TODO(reconcile)` in code)

- Never run on a device; never against live Keycloak/Zulip/Mastodon/APNs/FCM.
- Mastodon token: `MastodonTokenProvider` (OAuth app registration + browser code flow) is built and fake-tested;
  never run against a live Mastodon. Dev mode still sends the dev token to Mastodon.
- Push needs Agora's own Firebase project and APNs key, passed with `--dart-define`s (`lib/firebase_options.dart`); without them the app runs without push. See `push/README.md`.
- Requests list resolves names with one `GET /profile/{id}` per row (cached).
- Vault: notes and files, sharing with a safety-number check, opening what others share (watermark, no copy), proof files,
  one key per member (brought to another device with the key backup file or recovery), recovery key and trusted contacts.
  A date in a proof file counts only when Agora's record confirms it. Needs external security review.
- Workspaces: a notice only (opened on the web).
- `money/`: Wallet (`/v1/payments`), Deals (`/v1/escrow`), Look Then Pay (`/v1/lookthenpay`) and Idea Market
  (`/v1/ideamarket`). Each screen sits in a `FeatureGate` and shows only while `GET /v1/features` lists its module.
  Store rules: nothing here starts, funds or completes a payment, and no text about paying is a link; that is said in
  plain words (`OnTheWebsite`) and guarded by `test/agora/money/every_screen_test.dart`. Also on the web only: writing or
  changing deal terms, listing or handing over a file, payout accounts, Bitcoin keys and signing. Signatures carry the
  fingerprint of the text on the screen. Files of a deal stay on the phone (only SHA-256 is sent); a bought file is
  decrypted and compared on the phone (`lookthenpay_open.dart`, up to 50 MB). `money_links.dart` maps notifications.
- Shared by `money/`, `ip/` and `social/`: empty and switched-off states come from `widgets/empty_note.dart`. The API
  client sends `X-Agora-Client` on every request. Copies the file picker makes are deleted after use (`ip/files.dart`).
  `test/agora/walk_openapi_test.dart` checks every call of the three folders against the API description; a new client
  method must be listed there.
- Onboarding goal/career-stage options are hardcoded; should come from `/profile/taxonomy`.
- Nested `MaterialApp` (Agora root + `ZulipApp` in Chats): chats are opened through `chat/open_chat.dart`.
- Store ids are placeholders (see `../../UPSTREAM.md`). App icons and the launch image: `python3 tools/agora-icons.py`.
- Icons: Agora-owned screens use `widgets/agora_glyph.dart` (Material icons named in `glyphs.dart`, generated from
  `infra/branding/glyphs.json`).

## Sign-out and shared phones (audit N6, review R1/R2/R6)
`auth/device_wipe.dart`. Sign out asks first, then unregisters push and deletes the platform token, logs out every
chat (Zulip) account, revokes the feed token, deletes secure-storage keys (remembered calls, ...), clears image and
feature caches, then drops the Agora tokens. The vault private seed is never backed up by the phone, so it is kept
under an owner-scoped key (`agora.vault.x25519_seed.<user id>`) together with the owner marker `agora.device.owner`;
the confirmation explains this and offers "Also remove my vault key from this phone". Sign out everywhere (lost or
stolen device elsewhere) first calls `POST /v1/security/sign-out-everywhere`, asks the same question and warns that
without a copy elsewhere entries locked to the key cannot be opened again. Delete account removes everything.
At each sign-in the gate compares `agora.device.owner` with `GET /v1/account/me`: another member's data is wiped
before anything is shown (including the previous owner's vault seed); with no marker (fresh install, or an upgrade
from a version before the marker) the member is recorded as owner and nothing is wiped. A seed under the old
unscoped key is moved under the owner's key. After "Sign in again" (vault key replacement) the app checks that the
same member came back; a different member is signed out at once and the pending replacement is dropped.

## The larger tools (2026-12-25)
Each is hidden until `GET /v1/features` lists its module. The routes are in the client file, matched to the module's router.

| Tool | Files (`features/`) | On the phone | Website only (said on the screen) |
|---|---|---|---|
| Missing Piece | `missing_piece*.dart` | post, my requests with helpers (connect, add to a group, close with who helped), inbox, open board, ping settings, team invites | sharing calls and starting teams, replications |
| Second Opinion | `second_opinion*.dart` | ask, follow, accept/refuse/helpful/cancel/report, take and answer, expert profile | |
| Front Desk | `front_desk*.dart` | open a desk, invitations, queue (drafts, approve, answer, publish, set aside), away mode, what I asked | notes, AI settings, helpers, closing a desk; asking on a public page |
| Cold Read | `cold_read*.dart` | invitations, the 60 seconds, results, handing in, volunteering | |
| Paper Rooms | `paper_room*.dart`, `paper_clubs.dart` | open, join, leave, summary, audience; clubs with meetings, votes, suggestions | starting a club and its settings, reading map, translation |
| Who Has This Data | `data_finder*.dart` | search, ask, my requests, a group's decisions | listing datasets, deals |

- Cold Read: the time left always comes from the server (`GET /reads/{id}` after a restart or on return to the app), the
  text is dropped at zero, covered while the app is not in front, and never stored. Half-written answers are kept in the
  secure store for a day (`ColdReadDrafts`).
- Notifications of these tools open the item itself (`links.dart`, `_toolLink`); while the module is off they say so.
- `WebNote` shows a link only when the build has `AGORA_WEB_URL`.

Secure messages, when set up here: the sign-out question also offers "Also delete my secure messages from this phone",
ticked. Then the device is taken off the account (best effort) and its key and file are deleted, also without a
connection. Unticked, the sealed file and its key stay for the same member. Deleting the account and another member
signing in always delete them.

## AI features (`ai/`)

Screens for the modules that are off at launch; each shows only when `GET /v1/features` lists its module, and a
screen reached another way says "This is not available yet." and asks the server for nothing. Reached from Tools,
Settings > AI features, a group's page and notifications (`links.dart`).

| Module | Screens | Stays on the web |
|---|---|---|
| `agents` | `approvals_screen.dart` (built-in and connected-AI drafts as one list: full text, edit, approve after a question, reject), `my_ai_screen.dart` + `my_ai_assistant.dart` (on/off, switches, briefs, drafts, suggestions, usage, log), `prescreen_screen.dart`, `rooms_screen.dart`, `room_screen.dart`, the group assistant (`screens/group_assistant.dart`) | budgets (staff) |
| `byoagent` | `connected_ai_screen.dart` (Agora link to copy and steps; connecting starts in the AI app, consent opens the web), `connected_app_screens.dart` (permissions, groups, activity); members' AI apps on a group's page | consent, access keys |
| `bots` | bots on a group's page (`group_ai.dart`), `bot_screens.dart` (what it sees, share my messages, admin add / settings / remove) | making your own bot, staff review |
| `signedskills` | `skills_screen.dart` (browse, installed, mine), `skill_screen.dart` (install) | writing, signing, endorsing, checking signatures |

`test/agora/ai/server_shapes.json` holds answers captured from the real routers (ids renamed); the screens are
tested against them.

## Phone screens for features that are still off (`features/<name>/`)

Each shows only while the server lists its module in `GET /v1/features`; typed client in `client.dart`, shared layout
and private text fields (no autocorrect, suggestions or keyboard learning) in `features/private/`. Tests:
`test/agora/private/` (against saved answers of the real routers; accessibility in dark and light, twice text size at
320 and 430 px).

| Feature | On the phone | On the website only |
|---|---|---|
| Outside Ear | safety and crisis text first, ask with the identifying-detail check, status, adviser setup and offers, conversation for both sides, close, report, thank | - |
| Anomaly Drawer | list, guided entry, edit, delete, matches, the two consent steps | entries whose words stay on the device (the phone can rename them and switch comparing) |
| Handover | ask or start, interview with autosave, review, edit and file, filed documents, stalled projects, offers and open board | recording the finished hand-over of a project |
| Human Hand Record | my records, start one, add what people did and how AI was used, confirm or dispute, seal, correct, share exports | file fingerprints as evidence, checking a record file |
| Fine-tuning labs | labs, my projects, request, status, agree to a plan, accept or ask for changes, withdraw my data | plans, data, notes, training, hand-over recording, exam results; all staff work |

## Secure messages

`securemsg/` is the phone's client for `services/agora/modules/securemsg` (format `agora-pgp/v2`), with the same rules as
the web client (`web/src/lib/securemsg`): keys pinned on this phone, sending stopped until the member decides about a
changed key or a new group member, mail from unknown keys kept aside unopened, devices approved from another device,
replay protection, strict format, padding, and mail confirmed to the server only after it is stored.
**Not reviewed by outside cryptographers.** The app says so before setting up.

- `openpgp/`: Agora's own strict reader and writer of the OpenPGP packets it needs (RFC 9580). X25519, Ed25519, HKDF and
  AES-GCM come from `cryptography`; AES, RSA and the NIST curves from `pointycastle`. Neither has AES-OCB or AES key wrap,
  so `ocb.dart` (based on Dart PG, licence shown in the app) and `key_wrap.dart` compose them from Pointy Castle's AES;
  both are checked against the vectors of RFC 7253 and RFC 3394. The phone always makes v6 Curve25519 keys. It can write
  to v4 and v6 keys with RSA (3072 bits or more), NIST curves or Curve25519; not Curve448.
- `vault.dart`: one database file per member in the app's private folder. Every record is sealed on its own with a random
  key from the keychain (this device only, not in phone backups). No passphrase to type: the phone's own lock guards it.
- `backup.dart`: the web client's backup file, both ways. Backups with a key brought from another OpenPGP program, or of
  the post-quantum preview, open on the web only.
- `ui/`: covered in the app switcher; the keyboard is asked not to learn from what is typed.
- Not on the phone: bringing your own PGP key, exporting the key alone, the post-quantum preview, an unlock with face,
  fingerprint or passcode of its own, and blocking screenshots.

Interoperability is recorded: `test/agora/fixtures/securemsg_web.json` is written by the web client and opened by
`interop_test.dart`; `securemsg_phone.json` is written by the phone's code and opened by the web client's
`phone.test.ts`. Both files' headers say how to write them again. `live_test.dart` runs the whole flow against a
development server (`AGORA_SECUREMSG_LIVE=http://localhost:<port>`; skipped otherwise).

## Launch features
`features/launch_features.dart` reads `GET /v1/features`; non-core tools (Tools screen, group assistant, Second
Opinion, bots, assists) show only when enabled. Missing endpoint or any error: core only.
It is the ONE feature-switch client (the gating lane's `FeaturesClient.enabledModules` was folded into it): it parses the
server's `{"modules": {name: channel}, "staff": bool}` answer and exposes `isOn`/`anyOn`, `channels`, `labelOf`
(Labs / Alpha / Beta chip on Tools tiles; none for core and ga) and `staff`. `AgoraScope.of(context).launchFeatures`
is a `ChangeNotifier`: wrap UI in a `ListenableBuilder`.

## Seals, IP registry, Clean Title, contribution ledger (`ip/`)

Off until `GET /v1/features` lists `seal`, `ipregistry`, `cleantitle` or `ledger`; every screen is behind `IpGate`.
Reached from Tools, the group page (ledger) and notifications (`ip.dart`).

- Files and text are hashed (and blinded) on the phone as on the web (`ip/proof.dart`); test vectors are in
  `test/agora/fixtures/seal_*.json`. Content is only sent when the member turns on "Keep the content with Agora".
- Members choose people and items by name; no screen asks for an id or a fingerprint.
- Anything that would become public shows the patent warning with a box to tick.
- Attaching a Clean Title report to a deal and the printable seal certificate are web only.
- Tests: `ip_screens_test.dart` (states, guidelines, 320 px at 200%), `ip_flows_test.dart`, `ip_api_test.dart`
  (requests against the web's OpenAPI fixture), `ip_proof_test.dart`.

## Added 2026-12-25 (the web's core actions the phone still lacked)

- `screens/papers.dart` (`api/papers.dart`): bring in one's papers, from a verified researcher id or an unverified
  author page. Settings > Your papers, and linked from the last page of onboarding.
- `screens/reputation.dart` (`api/reputation.dart`), `widgets/cosmic_badge.dart`: rank card on profiles, the own page with
  the ladder, who sees it (also Settings > Privacy).
- `screens/group_rules.dart`, `screens/group_disputes.dart` (`api/governance.dart`): a group's rules, votes and disputes,
  from the group's page and from `governance.*` notifications.
- `screens/dead_ends.dart`, `screens/feedback.dart`, `screens/profile_preview.dart` ("What others see"),
  `screens/profile_edit.dart` (every field, who sees it, asks before losing changes).
- `screens/discover_empty.dart`: why nobody is left and what helps, in the server's words; Undo after Skip and Save; the
  saved people. "New people who fit my work" is in Settings > Notifications when the server offers it.
- `appearance.dart`: System, Dusk, Light or Sumi, kept on the phone also after signing out. The chat follows (Sumi: dark).
- `unread.dart`: the numbers on Chats and Alerts.
- `features/web_tools.dart`: a tool the server switches on that has no screen here opens its page of the website in the
  system's browser view inside the app (`launchModeFor`: Agora's own address only). Give a tool its own screen: add the
  tile to `features_hub.dart` and take its row out of `webTools`. The website's sign-in is its own: Android shares it with
  the app's sign-in page, an iPhone asks once.

Pictures of every screen: `AGORA_SHOTS=/tmp/shots flutter test test/agora/shots_test.dart` (small and big phone, dark and
light, large text). A new screen goes in `test/agora/every_screen.dart`, which the accessibility checks use too.

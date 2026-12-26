# Agora iPhone app: build and upload to TestFlight

The Agora app is a **Flutter** app (a fork of Zulip's open-source Flutter app). The Xcode project is in
`ios/` (`ios/Runner.xcworkspace`), but Flutter has to prepare it first, so the build goes through
`flutter build ipa`. The script in this folder does all of that for you.

> **Not tested on an iPhone yet, and never uploaded to App Store Connect.** The workflow `.github/workflows/ios.yml`
> builds the app without signing and starts it in a simulator; look there first to see whether the current code
> builds. Signing can only be tried with your Apple account, so expect to fix a setting or two on the first run.

## What you need

- A Mac with a current Xcode (iOS 15 is the minimum iOS version), with Xcode opened once so it installs its
  command line tools.
- CocoaPods: `brew install cocoapods` (or `sudo gem install cocoapods`).
- git.
- An Apple Developer Program membership, and Xcode signed in to that Apple ID
  (Xcode > Settings > Accounts). The script uses automatic signing.
- About 3 GB of free disk space (Flutter SDK, pods, build).

## Steps

### 1. Pick a bundle ID and make the App Store Connect record

1. Pick a bundle ID you control, for example `com.yourname.agora`. (The placeholder in the code,
   `org.agora.app`, is not registered to anyone you know; don't use it.)
2. In [App Store Connect](https://appstoreconnect.apple.com) > Apps > **+** > New App: platform iOS, any name
   that is free (for example "Agora" or "Agora Research"), language, the bundle ID from step 1 (register it
   first at developer.apple.com > Identifiers if it isn't in the list), and any SKU such as `agora-ios`.
3. The app uses two capabilities, **Push Notifications** and **App Groups** (`group.<bundle ID>`), plus a
   second bundle ID for its notification extension, `<bundle ID>.NotificationService`. Xcode's automatic
   signing normally creates all of these. If it complains, add them at developer.apple.com > Identifiers.

### 2. Fill in the settings

```sh
cd mobile
cp ios-testflight/agora-ios.env.example ios-testflight/agora-ios.env
open -e ios-testflight/agora-ios.env
```

Set `TEAM_ID` (developer.apple.com > Account > Membership details), `BUNDLE_ID`, and the server addresses
(the person who sent you this zip has them). Leave `BUILD_NAME=0.1.0` and `BUILD_NUMBER=1` for the first
upload; raise `BUILD_NUMBER` by one on every later upload.

### 3. Build

```sh
cd mobile
ios-testflight/build-ios.sh
```

The script:
1. downloads Flutter at the exact commit the app was developed with into `~/agora-flutter-sdk`
   (one time, about 1 GB; set `AGORA_FLUTTER_SDK` to use another folder). Don't use a Flutter from
   Homebrew or the stable channel: this app needs this specific `main`-channel Flutter.
2. writes your team, bundle ID and app group into `ios/Flutter/Zulip.xcconfig` and `lib/model/store.dart`
   (the app group must match in both, the script keeps them in step);
3. runs `flutter build ipa` with the server addresses baked in. This also runs `pod install`.

Result: `build/ios/archive/Runner.xcarchive`, and if Xcode could sign it automatically, an `.ipa` in
`build/ios/ipa/`.

### 4. If signing fails

Open `ios/Runner.xcworkspace` in Xcode (the workspace, not the `.xcodeproj`). For **both** targets,
**Runner** and **NotificationService**: Signing & Capabilities > tick "Automatically manage signing" and
pick your team. Check that App Groups shows `group.<your bundle ID>` on both. Then run the script again.

### 5. Upload

Either:
- **Transporter** (free on the Mac App Store): `open -a Transporter build/ios/ipa/*.ipa`, then Deliver; or
- **Xcode**: `open build/ios/archive/Runner.xcarchive`, then Distribute App > App Store Connect > Upload.
  If automatic signing fails at this step, choose manual signing and pick the App Store profile.

### 6. TestFlight

After 5 to 30 minutes the build shows under the app's TestFlight tab.
- **Internal testers** (people added to your App Store Connect team, up to 100) can install it right away.
- **External testers** (anyone by email or public link) need Apple's Beta App Review first, about a day.
  Apple will ask for a test sign-in for the reviewer; ask the person who sent this zip for one.
- **Export compliance:** the app's Info.plist says it uses no non-exempt encryption, so App Store Connect
  won't ask. The app does contain end-to-end encryption for one optional feature (the Vault), so check with
  the app owner before external testing whether that answer should change.

## Good to know

- **Sign-in** goes through Agora's own sign-in page (Keycloak) in a browser sheet. Accounts are by invitation;
  the servers must be running and the tester must have an account.
- **Chats tab** signs in with the member's Agora sign-in; nobody is asked for a chat server or a second log-in.
- **Links that open the app**: with a website set (`AGORA_WEB_URL`), the script signs with
  `ios/Runner/RunnerLinks.entitlements`, so the bundle ID also needs the **Associated Domains** capability (automatic
  signing normally adds it). The website must name the app too: `AGORA_IOS_APP_ID=<TEAM_ID>.<BUNDLE_ID>` on the server
  (`docs/RUNBOOK.md`, "Links that open the phone app"). `AGORA_LINKS=0` turns this off.
- **Help, Terms and Privacy links** (Settings > Help and support) open the Agora website: `AGORA_WEB_URL`, or
  `https://app.<AGORA_DOMAIN>` when only the domain is set. Left empty, the links are not shown.
- **App icon and launch screen** come from Agora's mark: `python3 tools/agora-icons.py` makes them again.
- **Notifications**: a build without the four `AGORA_FIREBASE_*` values gets none, and the app says so in
  Settings > Notifications. The values, the Apple key and the server settings are in `lib/agora/push/README.md`.
  Leave `AGORA_PUSH_RELAY_PUBLIC_KEY` empty unless a relay for the chat server is running.
- **Privacy answers and what App Review looks for**: `docs/app-store-privacy.md`.
- The app's display name is "Agora" (`ios/Runner/Info.plist`).
- Version shown in TestFlight comes from `BUILD_NAME` / `BUILD_NUMBER`, not from `pubspec.yaml`.

## Files

| Path | What |
|---|---|
| `ios-testflight/build-ios.sh` | The build script |
| `ios-testflight/agora-ios.env.example` | Settings template (your copy `agora-ios.env` is git-ignored) |
| `ios/Flutter/Zulip.xcconfig` | Team, bundle ID and app group, defined once |
| `ios/Runner.xcworkspace` | Xcode workspace (open this one) |
| `lib/agora/README.md` | What the Agora part of the app does |
| `UPSTREAM.md` | What was changed from Zulip's app |

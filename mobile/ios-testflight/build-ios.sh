#!/usr/bin/env bash
# Build the Agora iPhone app for TestFlight on a Mac.
# Usage (from the mobile/ folder):  ios-testflight/build-ios.sh
# Reads ios-testflight/agora-ios.env. See ios-testflight/README.md.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
mobile="$(cd "$here/.." && pwd)"
cd "$mobile"

env_file="$here/agora-ios.env"
[ -f "$env_file" ] || { echo "Missing $env_file: copy agora-ios.env.example to agora-ios.env and fill it in." >&2; exit 1; }
# shellcheck disable=SC1090
source "$env_file"

: "${TEAM_ID:?Set TEAM_ID in agora-ios.env}"
: "${BUNDLE_ID:?Set BUNDLE_ID in agora-ios.env}"
: "${BUILD_NAME:?Set BUILD_NAME}"
: "${BUILD_NUMBER:?Set BUILD_NUMBER}"
if [ -n "${AGORA_DOMAIN:-}" ]; then
  AGORA_API_URL="${AGORA_API_URL:-https://api.$AGORA_DOMAIN}"
  AGORA_MASTODON_URL="${AGORA_MASTODON_URL:-https://social.$AGORA_DOMAIN}"
  AGORA_OIDC_ISSUER="${AGORA_OIDC_ISSUER:-https://id.$AGORA_DOMAIN/realms/agora}"
  AGORA_CHAT_HOST="${AGORA_CHAT_HOST:-chat.$AGORA_DOMAIN}"
  AGORA_WEB_URL="${AGORA_WEB_URL:-https://app.$AGORA_DOMAIN}"
fi
for v in AGORA_API_URL AGORA_MASTODON_URL AGORA_OIDC_ISSUER; do
  val="${!v:-}"
  case "$val" in
    https://*) ;;
    *) echo "$v must be an https:// URL (got '$val')." >&2; exit 1 ;;
  esac
done
: "${AGORA_CHAT_HOST:?Set AGORA_CHAT_HOST (or AGORA_DOMAIN)}"
case "$BUNDLE_ID" in *[!A-Za-z0-9.-]*|"") echo "BUNDLE_ID may hold only letters, digits, dots and hyphens." >&2; exit 1 ;; esac
case "$TEAM_ID" in *[!A-Z0-9]*) echo "TEAM_ID should be 10 capital letters/digits." >&2; exit 1 ;; esac

# Notifications (both optional; ios-testflight/README.md, "Notifications"). These are public values, not secrets.
firebase_set=0
for v in AGORA_FIREBASE_PROJECT_ID AGORA_FIREBASE_SENDER_ID AGORA_FIREBASE_API_KEY AGORA_FIREBASE_IOS_APP_ID; do
  if [ -n "${!v:-}" ]; then firebase_set=$((firebase_set + 1)); fi
done
case "$firebase_set" in
  0) echo "Notifications: this build will get none (no AGORA_FIREBASE_* values)." ;;
  4) echo "Notifications: Agora's own are set up in this build." ;;
  *) echo "Set all four AGORA_FIREBASE_* values, or none of them." >&2; exit 1 ;;
esac
relay_key="${AGORA_PUSH_RELAY_PUBLIC_KEY:-}"
if [ -n "$relay_key" ] && ! [[ "$relay_key" =~ ^[A-Za-z0-9+/]{43}=$ ]]; then
  echo "AGORA_PUSH_RELAY_PUBLIC_KEY must be a 32-byte public key in base64 (44 characters ending in =)." >&2; exit 1
fi

# 1. Flutter at the exact commit this app is built and tested with (Flutter main channel): pubspec.yaml names it.
flutter_commit="$(sed -n 's/^  flutter: .*# \([0-9a-f]\{40\}\)$/\1/p' pubspec.yaml)"
[ -n "$flutter_commit" ] || { echo "Could not read the Flutter commit from pubspec.yaml." >&2; exit 1; }
sdk="${AGORA_FLUTTER_SDK:-$HOME/agora-flutter-sdk}"
if [ ! -d "$sdk/.git" ]; then
  echo "Downloading Flutter into $sdk (one time, about 1 GB)..."
  git clone --filter=blob:none https://github.com/flutter/flutter.git "$sdk"
fi
if [ "$(git -C "$sdk" rev-parse HEAD)" != "$flutter_commit" ]; then
  git -C "$sdk" fetch --tags origin main
  git -C "$sdk" checkout --quiet "$flutter_commit"
fi
flutter="$sdk/bin/flutter"
"$flutter" --version

# 2. Team, bundle id and app group (one place each; see ios/Flutter/Zulip.xcconfig).
app_group="group.$BUNDLE_ID"
perl -pi -e "s/^DEVELOPMENT_TEAM=.*/DEVELOPMENT_TEAM=$TEAM_ID/; s/^AGORA_BUNDLE_ID=.*/AGORA_BUNDLE_ID=$BUNDLE_ID/; s/^ZULIP_APP_GROUP_IDENTIFIER=.*/ZULIP_APP_GROUP_IDENTIFIER=$app_group/" ios/Flutter/Zulip.xcconfig
perl -pi -e "s/const iosAppGroupIdentifier = '[^']*';/const iosAppGroupIdentifier = '$app_group';/" lib/model/store.dart
grep -q "DEVELOPMENT_TEAM=$TEAM_ID" ios/Flutter/Zulip.xcconfig
grep -q "iosAppGroupIdentifier = '$app_group'" lib/model/store.dart
# Links to Agora's website open the app: needs the Associated Domains capability and, on the website,
# AGORA_IOS_APP_ID="$TEAM_ID.$BUNDLE_ID" (docs/RUNBOOK.md). AGORA_LINKS=0 leaves them to the browser.
web_host=""
if [[ "${AGORA_LINKS:-1}" = 1 && "${AGORA_WEB_URL:-}" =~ ^https://([A-Za-z0-9.-]+)/?$ ]]; then web_host="${BASH_REMATCH[1]}"; fi
if [ -n "$web_host" ]; then entitlements=Runner/RunnerLinks.entitlements; else entitlements=Runner/Runner.entitlements; fi
perl -pi -e "s/^AGORA_WEB_HOST=.*/AGORA_WEB_HOST=$web_host/; s#^AGORA_RUNNER_ENTITLEMENTS=.*#AGORA_RUNNER_ENTITLEMENTS=$entitlements#" ios/Flutter/Zulip.xcconfig
grep -q "^AGORA_RUNNER_ENTITLEMENTS=$entitlements\$" ios/Flutter/Zulip.xcconfig
echo "Website links open the app: ${web_host:-no}"
echo "Signing: team $TEAM_ID, bundle id $BUNDLE_ID, app group $app_group"

# 3. Build the archive (and an .ipa if Xcode can sign it automatically).
defines=(
  --dart-define=AGORA_AUTH_MODE=oidc
  --dart-define=AGORA_API_URL="$AGORA_API_URL"
  --dart-define=AGORA_MASTODON_URL="$AGORA_MASTODON_URL"
  --dart-define=AGORA_OIDC_ISSUER="$AGORA_OIDC_ISSUER"
  --dart-define=AGORA_CHAT_HOST="$AGORA_CHAT_HOST"
  # Help, Terms, Privacy and Rules links in Settings > Help and support (empty: the links are not shown).
  --dart-define=AGORA_WEB_URL="${AGORA_WEB_URL:-}"
  --dart-define=AGORA_FIREBASE_PROJECT_ID="${AGORA_FIREBASE_PROJECT_ID:-}"
  --dart-define=AGORA_FIREBASE_SENDER_ID="${AGORA_FIREBASE_SENDER_ID:-}"
  --dart-define=AGORA_FIREBASE_API_KEY="${AGORA_FIREBASE_API_KEY:-}"
  --dart-define=AGORA_FIREBASE_IOS_APP_ID="${AGORA_FIREBASE_IOS_APP_ID:-}"
  --dart-define=AGORA_PUSH_RELAY_PUBLIC_KEY="$relay_key"
)
"$flutter" pub get
"$flutter" build ipa --release --build-name "$BUILD_NAME" --build-number "$BUILD_NUMBER" "${defines[@]}" \
  || echo "flutter build ipa reported an error. If build/ios/archive/Runner.xcarchive exists, upload it from Xcode (README step 5)."

echo
ls -la build/ios/ipa/*.ipa 2>/dev/null || true
ls -d build/ios/archive/Runner.xcarchive 2>/dev/null || true
echo "Next: upload with Transporter (the .ipa) or Xcode Organizer (the .xcarchive). See README step 5."

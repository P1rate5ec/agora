#!/usr/bin/env bash
# Installs a simulator build of the app in an iPhone simulator, opens it, checks that it stays open and takes a picture.
# Usage, on a Mac, from the mobile/ folder:
#   flutter build ios --simulator --debug && tools/ios-simulator-smoke.sh [build/ios/iphonesimulator/Runner.app] [out folder]
# Used by .github/workflows/ios.yml. Works with the bash 3.2 every Mac has.
set -euo pipefail

app="${1:-build/ios/iphonesimulator/Runner.app}"
out="${2:-build/ios-smoke}"
wait_seconds="${SMOKE_WAIT_SECONDS:-45}"
[ -d "$app" ] || { echo "No simulator build at $app." >&2; exit 1; }
mkdir -p "$out"

bundle_id="$(/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$app/Info.plist")"
echo "App: $bundle_id"

# The newest iOS that has an iPhone, and the first iPhone there.
udid="$(xcrun simctl list devices available --json | python3 -c '
import json, re, sys
best = None
for runtime, devices in json.load(sys.stdin)["devices"].items():
    m = re.search(r"\.iOS-(\d+)-(\d+)", runtime)
    phones = [d for d in devices if d["name"].startswith("iPhone")]
    if m and phones:
        version = (int(m.group(1)), int(m.group(2)))
        if best is None or version > best[0]:
            best = (version, phones[0])
if best is None:
    sys.exit("No iPhone simulator is installed.")
print("Simulator: %s, iOS %d.%d" % (best[1]["name"], *best[0]), file=sys.stderr)
print(best[1]["udid"])
')"

started_here=0
finish() { if [ "$started_here" = 1 ]; then xcrun simctl shutdown "$udid" || true; fi; }
trap finish EXIT
booted="$(xcrun simctl list devices booted)"
case "$booted" in
  *"$udid"*) ;;
  *) started_here=1; xcrun simctl boot "$udid" ;;
esac
xcrun simctl bootstatus "$udid" -b

xcrun simctl install "$udid" "$app"
xcrun simctl launch "$udid" "$bundle_id"

running() { xcrun simctl spawn "$udid" launchctl list | grep "UIKitApplication:$bundle_id" | grep -qv '^-'; }
result=0
waited=0
while [ "$waited" -lt "$wait_seconds" ]; do
  sleep 5
  waited=$((waited + 5))
  if ! running; then
    echo "The app closed within $waited seconds." >&2
    result=1
    break
  fi
done

xcrun simctl io "$udid" screenshot "$out/first-screen.png" || result=1
xcrun simctl spawn "$udid" log show --last 5m --style compact --predicate 'process == "Runner"' > "$out/app.log" 2>&1 || true
crashes="$HOME/Library/Logs/DiagnosticReports"
if [ "$result" != 0 ] && [ -d "$crashes" ]; then
  find "$crashes" -name 'Runner*' -mmin -10 -exec cp {} "$out/" \; || true
fi
if grep -q "Unhandled Exception" "$out/app.log"; then
  echo "The app logged an unhandled exception:" >&2
  grep -m 5 -A 6 "Unhandled Exception" "$out/app.log" >&2
  result=1
fi
if [ "$result" = 0 ]; then echo "The app opened and stayed open for $waited seconds."; fi
exit "$result"

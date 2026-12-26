#!/usr/bin/env bash
# After the group's admins or their keys changed: make a new recovery bundle that only the CURRENT admins can open.
#   sudo agora-rekey recipients.txt      (the file from the workspace page in Agora: one age1... public key per line)
# On an encrypted workspace the disk passphrase is replaced too, so an old bundle no longer opens the disk. The app
# passwords in the bundle stay the same: change them in each app if somebody who knew them has left.
set -euo pipefail
umask 077
NEW_RECIPIENTS="${1:?usage: agora-rekey recipients.txt}"
IMG=/var/lib/agora/data.img
MOUNT=/srv/workspace
grep -qE '^age1' "$NEW_RECIPIENTS" || { echo "no age public key in $NEW_RECIPIENTS" >&2; exit 1; }
if grep -vE '^age1[0-9a-z]{58}$' "$NEW_RECIPIENTS" | grep -q '[^[:space:]]'; then
  echo "every line must be one age1... public key" >&2; exit 1
fi
ENCRYPTED="$(jq -r 'if .encrypted_volume == false then "false" else "true" end' /etc/agora/workspace.json)"
[ -d "$MOUNT/secrets" ] || { echo "unlock the workspace first (agora-unlock)" >&2; exit 1; }
mkdir -p /run/agora
OLD=/run/agora/rekey.old NEW=/run/agora/rekey.new BUNDLE=/run/agora/rekey.bundle
trap 'shred -u "$OLD" "$NEW" "$BUNDLE" 2>/dev/null || true' EXIT
: > "$OLD"; : > "$NEW"
if [ "$ENCRYPTED" = "true" ]; then
  read -r -s -p "Current workspace passphrase: " PASS; echo
  printf '%s' "$PASS" > "$OLD"
  cryptsetup open --test-passphrase --key-file "$OLD" "$IMG" || { echo "that passphrase does not fit" >&2; exit 1; }
  openssl rand -base64 48 | tr -d '\n' > "$NEW"
  cryptsetup luksAddKey --batch-mode --key-file "$OLD" "$IMG" "$NEW"
fi
{ if [ "$ENCRYPTED" = "true" ]; then echo "luks_passphrase=$(cat "$NEW")"; fi; cat "$MOUNT"/secrets/*.env; } > "$BUNDLE"
age -R "$NEW_RECIPIENTS" -o /srv/keys/bundle.age.new "$BUNDLE"
chmod 0644 /srv/keys/bundle.age.new
mv /srv/keys/bundle.age.new /srv/keys/bundle.age
install -m 0644 "$NEW_RECIPIENTS" /etc/agora/recipients.txt
# Last: until here both passphrases work, so a stop half way never locks anybody out.
if [ "$ENCRYPTED" = "true" ]; then cryptsetup luksRemoveKey --batch-mode "$IMG" "$OLD"; fi
echo "Done. Download the new bundle from /.well-known/agora-keys/bundle.age, check that you can open it, then tell"
echo "Agora on the workspace page that the new keys are in place."

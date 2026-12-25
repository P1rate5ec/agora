#!/usr/bin/env bash
# After a reboot or resume: an admin pastes the passphrase (decrypted on THEIR device) to unlock the volume.
set -euo pipefail
IMG=/var/lib/agora/data.img
if ! [ -e "$IMG" ]; then echo "this workspace has no encrypted volume; nothing to unlock"; exit 0; fi
if ! [ -e /dev/mapper/workspace ]; then
  read -r -s -p "Workspace passphrase: " PASS; echo
  printf '%s' "$PASS" | cryptsetup open --key-file - "$IMG" workspace
fi
mountpoint -q /srv/workspace || mount /dev/mapper/workspace /srv/workspace
cd /opt/agora && docker compose up -d
systemctl reset-failed agora-upload-hook 2>/dev/null || true
systemctl restart agora-upload-hook 2>/dev/null || true

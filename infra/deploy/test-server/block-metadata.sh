#!/usr/bin/env bash
# Test server only: stop containers from reaching the GCP metadata server (169.254.169.254). From there any code
# running in a container (an SSRF in a web app, a compromised image) could take the VM service account's OAuth token
# (pen test 2026-12-06: reachable from api and mastodon-web; the account has project Editor). No container needs it;
# the host itself (guest agent, setup.sh) still reaches it, because DOCKER-USER only sees forwarded container traffic.
# DNS (port 53) stays open: on GCP the same address is the VPC resolver that Docker's embedded DNS forwards to.
# Installs a boot-time systemd unit so the rule comes back after a reboot. Idempotent. Run with sudo on the VM.
set -euo pipefail
rule=(DOCKER-USER -d 169.254.169.254/32 -p tcp ! --dport 53 -j REJECT)
iptables -C "${rule[@]}" 2>/dev/null || iptables -I "${rule[@]}"
cat >/etc/systemd/system/agora-block-metadata.service <<'UNIT'
[Unit]
Description=Agora: containers may not reach the GCP metadata server
After=docker.service
Requires=docker.service

[Service]
Type=oneshot
ExecStart=/bin/sh -c 'iptables -C DOCKER-USER -d 169.254.169.254/32 -p tcp ! --dport 53 -j REJECT 2>/dev/null || iptables -I DOCKER-USER -d 169.254.169.254/32 -p tcp ! --dport 53 -j REJECT'
RemainAfterExit=yes

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable agora-block-metadata.service >/dev/null
echo "metadata server blocked for containers"

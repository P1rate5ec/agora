# The pretend server of server-drill.sh: what a rented Ubuntu 24.04 server has after its set-up. Never used for real.
FROM ubuntu:24.04
ENV container=docker DEBIAN_FRONTEND=noninteractive
RUN apt-get update -q && apt-get install -yq --no-install-recommends systemd systemd-sysv dbus docker.io docker-buildx docker-compose-v2 iptables openssl python3 curl ca-certificates git unzip zip sudo restic age cron socat procps iproute2 >/dev/null && apt-get clean
COPY ca.crt /usr/local/share/ca-certificates/drill-ca.crt
RUN { [ -s /usr/local/share/ca-certificates/drill-ca.crt ] || rm /usr/local/share/ca-certificates/drill-ca.crt; } && update-ca-certificates && systemctl mask systemd-udevd systemd-udev-trigger systemd-modules-load sys-kernel-debug.mount sys-kernel-tracing.mount systemd-resolved getty.target console-getty systemd-logind systemd-networkd-wait-online apt-daily.timer apt-daily-upgrade.timer fstrim.timer
STOPSIGNAL SIGRTMIN+3
CMD ["/sbin/init"]

#!/bin/bash
# One-time setup of the LIVE VM (Ubuntu 24.04). Run it once as root, e.g. Azure portal ->
# the VM -> Operations -> Run command -> RunShellScript -> paste this file -> Run.
# Safe to run again: it only adds what is missing.
#
# Installs Docker, creates the folders, and starts Caddy (HTTPS) from /etc/borek-flow-live/Caddyfile
# once that file exists. The app itself is started by the GitHub "Deploy live" workflow.
set -euo pipefail

# Docker Engine + compose plugin from Docker's own repository.
if ! command -v docker >/dev/null 2>&1; then
  apt-get update
  apt-get install -y ca-certificates curl
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  . /etc/os-release
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${VERSION_CODENAME} stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update
  apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin git
  systemctl enable --now docker
fi

# Settings (env.live, Caddyfile) and database backups. Only root can read them.
install -d -m 0700 /etc/borek-flow-live
install -d -m 0700 /var/backups/borek-flow-live

# Automatic security updates for the operating system.
apt-get install -y unattended-upgrades
dpkg-reconfigure -f noninteractive unattended-upgrades

# Caddy (HTTPS) as soon as the Caddyfile is in place.
if [ -f /etc/borek-flow-live/Caddyfile ] && ! docker ps --format '{{.Names}}' | grep -qx caddy; then
  docker rm -f caddy >/dev/null 2>&1 || true
  docker run -d --name caddy --restart unless-stopped --network host \
    -v /etc/borek-flow-live/Caddyfile:/etc/caddy/Caddyfile:ro \
    -v caddy_data:/data -v caddy_config:/config \
    caddy:2-alpine
fi

docker --version
docker compose version
echo "Setup done. Missing files in /etc/borek-flow-live:"
for f in env.live Caddyfile; do [ -f "/etc/borek-flow-live/$f" ] || echo "  - $f"; done

#!/usr/bin/env bash
# Instala Docker Engine (repo oficial de Docker) en Ubuntu, nativo o dentro de WSL2.
# Requiere systemd (en WSL: /etc/wsl.conf con [boot] systemd=true).
# Uso: sudo bash scripts/setup/install-docker-wsl.sh
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "Ejecutá este script con sudo: sudo bash $0" >&2
  exit 1
fi

TARGET_USER="${SUDO_USER:-$(logname)}"

apt-get update
apt-get install -y ca-certificates curl

install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
chmod a+r /etc/apt/keyrings/docker.asc

CODENAME="$(. /etc/os-release && echo "${UBUNTU_CODENAME:-$VERSION_CODENAME}")"
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${CODENAME} stable" \
  > /etc/apt/sources.list.d/docker.list

apt-get update
apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin

systemctl enable --now docker
usermod -aG docker "$TARGET_USER"

echo
echo "Docker instalado. Cerrá y volvé a abrir la terminal de Ubuntu (o ejecutá 'newgrp docker')"
echo "y verificá con: docker run --rm hello-world"

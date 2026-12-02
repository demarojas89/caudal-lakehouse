#!/usr/bin/env bash
# Hace que el endpoint S3 local (caudal-minio) resuelva también desde WSL.
# En Docker, caudal-minio es un alias de red del servicio MinIO; en WSL apunta a 127.0.0.1,
# donde el compose publica el puerto 9000. Así hay un único endpoint válido en todos lados.
#
# Uso (una vez): sudo bash scripts/setup/configure-hosts-wsl.sh
# Idempotente. Para revertir: borrar la línea de /etc/hosts y generateHosts de /etc/wsl.conf.
set -euo pipefail

HOSTNAME_S3="caudal-minio"

if [[ $EUID -ne 0 ]]; then
  echo "ERROR: correlo con sudo" >&2
  exit 1
fi

# 1. WSL regenera /etc/hosts en cada arranque: hay que desactivarlo para que la entrada persista.
if grep -Eq '^\s*generateHosts\s*=\s*false' /etc/wsl.conf 2>/dev/null; then
  echo "wsl.conf: generateHosts=false ya estaba"
elif grep -q '^\[network\]' /etc/wsl.conf 2>/dev/null; then
  sed -i '/^\[network\]/a generateHosts = false' /etc/wsl.conf
  echo "wsl.conf: agregado generateHosts=false en [network]"
else
  printf '\n[network]\ngenerateHosts = false\n' >> /etc/wsl.conf
  echo "wsl.conf: agregada sección [network] con generateHosts=false"
fi

# 2. Entrada en /etc/hosts. Primero se quita la del nombre anterior del proyecto (dmf-minio).
if grep -Eq '^127\.0\.0\.1\s+dmf-minio\b' /etc/hosts; then
  sed -i '/^127\.0\.0\.1\s\+dmf-minio\b/d' /etc/hosts
  echo "/etc/hosts: quitada la entrada vieja dmf-minio"
fi
if grep -Eq "^127\.0\.0\.1\s+.*\b${HOSTNAME_S3}\b" /etc/hosts; then
  echo "/etc/hosts: ${HOSTNAME_S3} ya estaba"
else
  printf '127.0.0.1\t%s\t# caudal-lakehouse: endpoint S3 local\n' "$HOSTNAME_S3" >> /etc/hosts
  echo "/etc/hosts: agregado 127.0.0.1 ${HOSTNAME_S3}"
fi

getent hosts "$HOSTNAME_S3"

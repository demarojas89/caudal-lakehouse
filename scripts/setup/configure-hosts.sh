#!/usr/bin/env bash
# Hace que el endpoint S3 local (caudal-minio) resuelva también desde el host: Linux, macOS o WSL.
# En Docker, caudal-minio es un alias de red del servicio MinIO; en el host apunta a 127.0.0.1,
# donde el compose publica el puerto 9000. Así hay un único endpoint válido en todos lados.
#
# Uso (una vez): sudo bash scripts/setup/configure-hosts.sh
# Idempotente. En WSL además desactiva la regeneración de /etc/hosts (generateHosts = false en
# /etc/wsl.conf), para que la entrada sobreviva a los reinicios.
# Para revertir: borrar la línea de /etc/hosts (y, en WSL, generateHosts de /etc/wsl.conf).
#
# Para los tests: CAUDAL_OS (linux | macos | wsl), CAUDAL_HOSTS_FILE y CAUDAL_WSL_CONF.
set -euo pipefail

HOSTNAME_S3="caudal-minio"
IP="127.0.0.1"
LINEA="$(printf '%s\t%s\t# caudal-lakehouse: endpoint S3 local' "$IP" "$HOSTNAME_S3")"
HOSTS="${CAUDAL_HOSTS_FILE:-/etc/hosts}"
WSL_CONF="${CAUDAL_WSL_CONF:-/etc/wsl.conf}"

detectar_sistema() {
  if [ "$(uname -s)" = "Darwin" ]; then
    echo macos
  elif grep -qi microsoft /proc/version 2>/dev/null; then
    echo wsl
  else
    echo linux
  fi
}

SISTEMA="${CAUDAL_OS:-$(detectar_sistema)}"
case "$SISTEMA" in
  linux | macos | wsl) ;;
  *)
    echo "ERROR: sistema desconocido: $SISTEMA (linux, macos o wsl)" >&2
    exit 2
    ;;
esac

if [ ! -w "$HOSTS" ]; then
  echo "ERROR: no se puede escribir $HOSTS: correlo con sudo (sudo bash $0)" >&2
  exit 1
fi

tmp="$(mktemp)"
trap 'rm -f "$tmp"' EXIT

# Copia el temporal encima del destino sin reemplazar el archivo (respeta permisos y enlaces).
volcar() {
  cat "$tmp" > "$1"
}

# 1. Si caudal-minio ya apunta a otra IP, no se toca nada: hay que decidirlo a mano.
otras_ips="$(awk -v h="$HOSTNAME_S3" -v ip="$IP" '
  { sub(/#.*/, ""); for (i = 2; i <= NF; i++) if ($i == h && $1 != ip) print $1 }' "$HOSTS")"
if [ -n "$otras_ips" ]; then
  echo "ERROR: $HOSTS ya tiene $HOSTNAME_S3 apuntando a $(echo "$otras_ips" | tr '\n' ' ')" >&2
  echo "       Tiene que ser $IP. Corregí esa línea a mano y volvé a correr el script." >&2
  exit 1
fi

# 2. Entradas en /etc/hosts: se quita la del nombre anterior del proyecto (dmf-minio) y se agrega
#    la de caudal-minio si falta.
awk -v ip="$IP" '
  { linea = $0; sub(/#.*/, "", linea); n = split(linea, campo, /[ \t]+/) }
  campo[1] == "" { inicio = 2 } campo[1] != "" { inicio = 1 }
  {
    if (campo[inicio] == ip) for (i = inicio + 1; i <= n; i++) if (campo[i] == "dmf-minio") next
    print
  }' "$HOSTS" > "$tmp"
if ! cmp -s "$tmp" "$HOSTS"; then
  volcar "$HOSTS"
  echo "$HOSTS: quitada la entrada vieja dmf-minio"
fi

ya_esta="$(awk -v h="$HOSTNAME_S3" '{ sub(/#.*/, ""); for (i = 2; i <= NF; i++) if ($i == h) print }' "$HOSTS")"
if [ -n "$ya_esta" ]; then
  echo "$HOSTS: $HOSTNAME_S3 ya estaba"
else
  { cat "$HOSTS"; [ -s "$HOSTS" ] && [ -n "$(tail -c 1 "$HOSTS")" ] && echo; echo "$LINEA"; } > "$tmp"
  volcar "$HOSTS"
  echo "$HOSTS: agregado $IP $HOSTNAME_S3"
fi

# 3. Solo en WSL: generateHosts = false en [network], o WSL reescribe /etc/hosts al arrancar.
if [ "$SISTEMA" = "wsl" ]; then
  if grep -Eq '^[[:space:]]*generateHosts[[:space:]]*=[[:space:]]*false' "$WSL_CONF" 2>/dev/null; then
    echo "$WSL_CONF: generateHosts = false ya estaba"
  else
    if [ -f "$WSL_CONF" ]; then
      awk '
        /^[[:space:]]*\[/ { en_network = ($0 ~ /^[[:space:]]*\[network\]/) }
        en_network && /^[[:space:]]*generateHosts[[:space:]]*=/ { next }
        { print }
        en_network && /^[[:space:]]*\[network\]/ { print "generateHosts = false"; hecho = 1 }
        END { if (!hecho) printf "\n[network]\ngenerateHosts = false\n" }' "$WSL_CONF" > "$tmp"
    else
      printf '[network]\ngenerateHosts = false\n' > "$tmp"
    fi
    volcar "$WSL_CONF"
    echo "$WSL_CONF: generateHosts = false (se aplica después de 'wsl --shutdown' desde Windows)"
  fi
fi

# 4. Verificación con el resolvedor del sistema (solo sobre el /etc/hosts real).
if [ -z "${CAUDAL_HOSTS_FILE:-}" ]; then
  if [ "$SISTEMA" = "macos" ]; then
    dscacheutil -q host -a name "$HOSTNAME_S3"
  else
    getent hosts "$HOSTNAME_S3"
  fi
fi

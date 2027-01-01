#!/bin/sh
# Arranca nas-sort con el usuario PUID:PGID (en Unraid, 99:100 = nobody:users).
# Solo se cambia el propietario de /config. Nunca se toca /dest ni los originales.
set -eu

PUID="${PUID:-99}"
PGID="${PGID:-100}"
UMASK="${UMASK:-002}"

if [ "$(id -u)" = "0" ]; then
  if ! getent group "$PGID" >/dev/null 2>&1; then
    groupadd -o -g "$PGID" nassort
  fi
  if ! getent passwd "$PUID" >/dev/null 2>&1; then
    useradd -o -u "$PUID" -g "$PGID" -M -d /config -s /usr/sbin/nologin nassort
  fi
  mkdir -p /config
  chown -R "$PUID:$PGID" /config
  umask "$UMASK"
  exec gosu "$PUID:$PGID" "$@"
fi

umask "$UMASK"
exec "$@"

#!/bin/sh
# Arranque del contenedor de Ludus: deja /data escribible para el usuario ludus y corre, sin privilegios, el arranque
# en la nube (ludus/nube.py): baja de GitHub la última versión de LUDUS_REPO y se actualiza solo. Sin LUDUS_REPO corre
# el código de la imagen.
set -eu
DATA="$(dirname "${LUDUS_DB:-/data/ludus.db}")"
PORT="${PORT:-3000}"
mkdir -p "$DATA" 2>/dev/null || true

if [ "$(id -u)" = 0 ]; then
  # Un disco recién montado suele venir de root: se lo damos a ludus (solo si hace falta, para no recorrer todo).
  [ "$(stat -c %u "$DATA" 2>/dev/null || echo 0)" = 10001 ] || chown -R 10001:10001 "$DATA" 2>/dev/null || true
  set -- setpriv --reuid=10001 --regid=10001 --clear-groups --inh-caps=-all
else
  set --
fi

# Si /data no se puede escribir, Ludus igual arranca, pero avisa fuerte: todo se perdería en el próximo reinicio.
if ! "$@" sh -c "touch '$DATA/.escribible' && rm -f '$DATA/.escribible'" 2>/dev/null; then
  echo "AVISO: $DATA no se puede escribir. Uso /tmp/ludus: la base y los archivos de los Bots se pierden al reiniciar." >&2
  echo "AVISO: montá un disco persistente en $DATA." >&2
  export LUDUS_DB=/tmp/ludus/ludus.db LUDUS_CODIGO=/tmp/ludus/codigo
  mkdir -p /tmp/ludus && { [ "$(id -u)" != 0 ] || chown 10001:10001 /tmp/ludus; }
fi

# Un HOME propio y escribible (Chromium y fontconfig guardan cachés ahí).
export HOME="$DATA/home"
mkdir -p "$HOME" 2>/dev/null && { [ "$(id -u)" != 0 ] || chown 10001:10001 "$HOME"; } || true
export PORT
cd /app
exec "$@" python -m ludus.nube

#!/bin/sh
# Instala Ludus en esta compu (Linux), sin sudo: un entorno de Python propio, Ludus con su Computer y su Chromium.
# Se puede correr de nuevo: actualiza. Lo único que pide sudo (las librerías de Chromium) lo imprime al final.
#
#   sh deploy/local/instalar.sh            (o LUDUS_VENV=/otra/ruta sh deploy/local/instalar.sh)
set -eu
VENV="${LUDUS_VENV:-$HOME/.ludus-venv}"
FUENTE="${LUDUS_FUENTE:-https://github.com/Portuno/deprocast-build-ludus/archive/refs/heads/main.zip}"

if ! python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
  echo "Hace falta Python 3.11 o más nuevo (python3 --version)." >&2
  exit 1
fi
if [ ! -x "$VENV/bin/python" ]; then
  if ! python3 -m venv "$VENV"; then
    echo "No se pudo crear el entorno. En Ubuntu/Debian: sudo apt install python3-venv" >&2
    exit 1
  fi
fi
"$VENV/bin/pip" install --quiet --upgrade pip
"$VENV/bin/pip" install --quiet --upgrade "ludus[computer] @ $FUENTE"
"$VENV/bin/playwright" install chromium

echo
echo "Ludus instalado en $VENV."
if ! "$VENV/bin/python" -c 'from playwright.sync_api import sync_playwright as s; p = s().start(); p.chromium.launch().close(); p.stop()' 2>/dev/null; then
  echo "Falta un paso con sudo (una sola vez), para las librerías que usa Chromium:"
  echo "  sudo $VENV/bin/playwright install-deps chromium"
fi
echo
"$VENV/bin/python" -m ludus.local revisar || true

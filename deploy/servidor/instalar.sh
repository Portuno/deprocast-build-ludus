#!/usr/bin/env bash
# Instala (o actualiza) Ludus con sus Bots en esta máquina, con Docker y un túnel HTTPS de Cloudflare.
#
#   ./deploy/servidor/instalar.sh            # la primera vez pregunta las claves; después solo actualiza
#   ./deploy/servidor/instalar.sh token      # muestra el token del panel
#   ./deploy/servidor/instalar.sh url        # la dirección del túnel rápido
#   ./deploy/servidor/instalar.sh claves     # volver a cargar las claves (NaN, Deprocast, túnel)
#
# Genera solo lo que es al azar (el token del panel y la clave de la bóveda) y lo guarda en
# deploy/servidor/.env (permisos 600, fuera de git). Las claves que pegás no se muestran en pantalla.
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV="$DIR/.env"
COMPOSE=(docker compose -f "$DIR/compose.yml")

azar() { head -c 48 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 40; }

leer() {  # leer CLAVE: el valor actual en .env (vacío si no está)
  [ -f "$ENV" ] || return 0
  awk -v k="$1" 'index($0, k "=") == 1 { print substr($0, length(k) + 2); exit }' "$ENV"
}

poner() {  # poner CLAVE VALOR: reemplaza o agrega, sin pasar el valor por sed
  local tmp; tmp="$(mktemp "$DIR/.env.XXXXXX")"
  K="$1" V="$2" awk 'BEGIN { k = ENVIRON["K"]; v = ENVIRON["V"]; hecho = 0 }
    index($0, k "=") == 1 { print k "=" v; hecho = 1; next } { print }
    END { if (!hecho) print k "=" v }' "$ENV" > "$tmp"
  chmod 600 "$tmp"; mv "$tmp" "$ENV"
}

preguntar() {  # preguntar "texto" [secreto]: lee de la terminal (sin eco si es secreto)
  local r
  if [ "${2:-}" = secreto ]; then read -rsp "$1: " r; echo >&2; else read -rp "$1: " r; fi
  printf '%s' "$r" | tr -d '\r' | sed 's/^[[:space:]]*//; s/[[:space:]]*$//'
}

claves() {
  echo
  echo "— NaN Builders (https://nan.builders → tu API key). Escribe las publicaciones y hace trabajar a los Bots."
  local nan; nan="$(preguntar "API key de NaN (Enter para dejar la actual)" secreto)"
  [ -n "$nan" ] && poner LUDUS_LLM_API_KEY "$nan" && poner LUDUS_NAN_API_KEY "$nan"

  echo
  echo "— Deprocast: la app con el permiso «cuentas» (da de alta la cuenta de cada Bot)."
  echo "  Pegá la dirección que muestra la app (sirve entera, con /api/apps/… incluido) y después el token dpc_…"
  local base tok
  base="$(preguntar "Dirección de tu Deprocast (Enter para dejar la actual)")"
  if [ -n "$base" ]; then
    base="${base%%/api/*}"; base="${base%/}"
    case "$base" in https://*) ;; *) echo "  Tiene que empezar con https://. No la cambio." >&2; base="" ;; esac
  fi
  if [ -n "$base" ]; then
    tok="$(preguntar "Token dpc_… de esa app" secreto)"; tok="${tok#Bearer }"
    case "$tok" in
      dpc_*) poner LUDUS_SECRET_DEPROCAST_DUENO "{\"base\":\"$base\",\"token\":\"$tok\"}" ;;
      *) echo "  Ese token no empieza con dpc_. No lo guardo." >&2 ;;
    esac
  fi

  echo
  echo "— Túnel de Cloudflare con nombre (dirección fija). Vacío = túnel rápido, con una dirección al azar"
  echo "  que cambia en cada arranque (sirve para probar)."
  local cf; cf="$(preguntar "Token del túnel (Enter para dejar el actual)" secreto)"
  [ -n "$cf" ] && poner CLOUDFLARE_TUNNEL_TOKEN "$cf"
  if [ -n "$(leer CLOUDFLARE_TUNNEL_TOKEN)" ]; then
    local pub; pub="$(preguntar "Dirección pública del túnel, ej. https://ludus.tu-dominio.com (Enter para dejar la actual)")"
    [ -n "$pub" ] && poner LUDUS_PUBLIC_URL "${pub%/}"
  fi
  return 0
}

url_rapida() {
  local u=""
  for _ in $(seq 1 30); do
    u="$("${COMPOSE[@]}" logs tunel-rapido 2>/dev/null | grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' | tail -1 || true)"
    [ -n "$u" ] && break; sleep 2
  done
  printf '%s' "$u"
}

case "${1:-}" in
  token) echo "Token del panel (LUDUS_ADMIN_TOKEN): $(leer LUDUS_ADMIN_TOKEN)"; exit 0 ;;
  url) echo "${LUDUS_PUBLIC_URL:-$(leer LUDUS_PUBLIC_URL)}"; u="$(url_rapida)"; [ -n "$u" ] && echo "$u"; exit 0 ;;
esac

if [ "${LUDUS_SIN_DOCKER:-}" != 1 ]; then
  command -v docker >/dev/null || { echo "Falta Docker: https://docs.docker.com/engine/install/" >&2; exit 1; }
  docker compose version >/dev/null 2>&1 || { echo "Falta el plugin «docker compose»." >&2; exit 1; }
fi

nuevo=0
if [ ! -f "$ENV" ]; then
  umask 077; cp "$DIR/.env.example" "$ENV"; chmod 600 "$ENV"; nuevo=1
  echo "Creé deploy/servidor/.env."
fi
# Lo que es al azar lo genera el instalador. Si ya existe, no se toca (cambiarlo cierra sesiones y rota cuentas).
actual="$(leer LUDUS_ADMIN_TOKEN)"; [ ${#actual} -ge 24 ] || poner LUDUS_ADMIN_TOKEN "$(azar)"
actual="$(leer LUDUS_CLAVE_BOVEDA)"; [ ${#actual} -ge 24 ] || poner LUDUS_CLAVE_BOVEDA "$(azar)"
# El ejemplo trae valores de muestra: que no queden como si fueran reales.
case "$(leer LUDUS_SECRET_DEPROCAST_DUENO)" in *tu-deprocast*) poner LUDUS_SECRET_DEPROCAST_DUENO "" ;; esac
case "$(leer LUDUS_PUBLIC_URL)" in *tu-dominio*) poner LUDUS_PUBLIC_URL "" ;; esac

if [ $nuevo = 1 ] || [ "${1:-}" = claves ]; then claves; fi

[ "${LUDUS_SIN_DOCKER:-}" = 1 ] && { echo "Listo el .env (sin Docker)."; exit 0; }

echo
echo "Construyendo y levantando Ludus…"
if [ -n "$(leer CLOUDFLARE_TUNNEL_TOKEN)" ]; then
  "${COMPOSE[@]}" up -d --build --remove-orphans ludus tunel
  "${COMPOSE[@]}" rm -sf tunel-rapido >/dev/null 2>&1 || true
  pub="$(leer LUDUS_PUBLIC_URL)"
else
  "${COMPOSE[@]}" --profile rapido up -d --build --remove-orphans ludus tunel-rapido
  echo "Esperando la dirección del túnel rápido…"
  pub="$(url_rapida)"
fi

echo
echo "Ludus está andando."
[ -n "$pub" ] && echo "  Panel:  $pub" || echo "  Panel:  (no encontré la dirección: ./deploy/servidor/instalar.sh url)"
echo "  Token:  ./deploy/servidor/instalar.sh token   (pegalo en el botón «Token» del panel)"
echo "  Logs:   docker compose -f deploy/servidor/compose.yml logs -f ludus"
echo "  Actualizar después de un git pull: ./deploy/servidor/instalar.sh"

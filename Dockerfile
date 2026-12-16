# Ludus completo (panel, API, MCP, los Bots y su Computer) en un contenedor: NaN Builders (Apps), Docker Compose u otro.
# Los Bots trabajan minutos seguidos y las rutinas necesitan un reloj: hace falta un proceso que siga vivo y una base
# que no se borre, cosas que Vercel no da. La base y las carpetas de los Bots viven en /data (disco persistente).
# La base es la imagen oficial de Playwright: trae Chromium y todo lo que necesita, así el Computer de cada Bot corre
# acá mismo (vista Computer y «Abrir su Computer»). La versión de pip tiene que coincidir con la de la imagen.
FROM mcr.microsoft.com/playwright/python:v1.63.0-noble

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    LUDUS_DB=/data/ludus.db \
    LUDUS_CODIGO=/data/codigo \
    LUDUS_REPO=Portuno/deprocast-build-ludus \
    LUDUS_RAMA=main \
    LUDUS_COMPUTER_DIR=/data/computer

WORKDIR /app
COPY pyproject.toml README.md app.py ./
COPY ludus ./ludus
COPY tenants ./tenants
COPY deploy/servidor/arranque.sh /usr/local/bin/ludus-arranque
RUN pip install --no-cache-dir . "playwright==1.63.0" "websockets>=12" \
 && useradd --system --uid 10001 --home /app ludus && mkdir -p /data && chown ludus:ludus /data \
 && chmod 755 /usr/local/bin/ludus-arranque

VOLUME ["/data"]
# El puerto sale de PORT si la plataforma lo define; si no, 3000.
EXPOSE 3000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/health' % os.environ.get('PORT', '3000'), timeout=4)"

# Arranca como root solo para dejarle /data al usuario ludus (un disco montado puede venir de root), y corre sin
# privilegios. Un solo servidor: la cola de cada Bot vive en memoria.
# Se actualiza solo: baja de GitHub la última versión de LUDUS_RAMA cada 5 min (ludus/nube.py), aunque la plataforma
# no vuelva a construir la imagen. Para correr siempre el código de la imagen: LUDUS_REPO vacío.
CMD ["ludus-arranque"]

# Ludus completo en un servidor (panel, API, MCP y los Bots), con la base en un volumen.
# Los Bots trabajan minutos seguidos: necesitan un proceso que siga vivo y una base que no se borre,
# cosas que Vercel no da. Ver BOTS.md.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    LUDUS_DB=/data/ludus.db

WORKDIR /app
COPY pyproject.toml README.md app.py ./
COPY ludus ./ludus
COPY tenants ./tenants
RUN pip install --no-cache-dir . \
 && useradd --system --uid 10001 --home /app ludus && mkdir -p /data && chown ludus:ludus /data

USER ludus
VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"

# Un solo proceso: la cola de cada Bot vive en memoria (dos procesos atenderían la misma cola dos veces).
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--proxy-headers"]

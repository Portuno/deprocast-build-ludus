# Estación del Computer de Ludus: Chromium + Playwright + el servidor de la estación.
# La imagen oficial de Playwright trae el navegador y sus dependencias; la versión de pip
# tiene que coincidir con la de la imagen.
FROM mcr.microsoft.com/playwright/python:v1.63.0-noble

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    LUDUS_COMPUTER_DIR=/data PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app
COPY pyproject.toml README.md ./
COPY ludus ./ludus
RUN pip install --no-cache-dir "playwright==1.63.0" "websockets>=12" . \
 && mkdir -p /data && chown pwuser:pwuser /data

# Usuario sin privilegios que ya trae la imagen de Playwright.
USER pwuser
VOLUME ["/data"]
EXPOSE 8770

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8770/salud', timeout=4)"

CMD ["python", "-m", "ludus.computer", "estacion", "--host", "0.0.0.0", "--puerto", "8770"]

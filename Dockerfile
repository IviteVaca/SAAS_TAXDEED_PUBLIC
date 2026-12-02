FROM python:3.12-slim-bookworm

RUN apt-get update && apt-get install -y --no-install-recommends \
        wget gnupg ca-certificates xvfb xauth fonts-liberation \
    && wget -q -O /tmp/chrome.deb https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb \
    && apt-get install -y --no-install-recommends /tmp/chrome.deb \
    && rm -rf /tmp/chrome.deb /var/lib/apt/lists/*

WORKDIR /app
COPY requirements-job.txt .
RUN pip install --no-cache-dir -r requirements-job.txt

COPY taxdeed/ taxdeed/
COPY mapa_condados.csv job.py entrypoint.sh ./
RUN tr -d '' < entrypoint.sh > /tmp/e && mv /tmp/e entrypoint.sh && chmod +x entrypoint.sh

ENV TAXDEED_CONTENEDOR=1 \
    TAXDEED_DATA_DIR=/data \
    TAXDEED_MAPA_CSV=/app/mapa_condados.csv \
    PYTHONUNBUFFERED=1
RUN mkdir /data

# Xvfb da una pantalla virtual: Chrome corre "con ventana", como en el escritorio
ENTRYPOINT ["/app/entrypoint.sh"]

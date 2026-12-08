# ---------------------------------------------------------------- base commune
FROM python:3.13-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Pango et polices : mise en page des exports PDF (WeasyPrint)
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-liberation fonts-dejavu-core fonts-noto-color-emoji graphviz \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

# ---------------------------------------------------------------- dev
# Le code est monté en volume (docker-compose.dev.yml) : rechargement automatique.
FROM base AS dev
COPY requirements-dev.txt .
RUN pip install -r requirements-dev.txt
COPY . .
EXPOSE 8000
CMD ["sh", "scripts/entrypoint.sh", "dev"]

# ---------------------------------------------------------------- prod
FROM base AS prod
RUN useradd --create-home --uid 1000 jarvis \
    && mkdir -p /data/documents && chown jarvis:jarvis /data/documents
COPY --chown=jarvis:jarvis . .
USER jarvis
EXPOSE 8000
CMD ["sh", "scripts/entrypoint.sh", "prod"]

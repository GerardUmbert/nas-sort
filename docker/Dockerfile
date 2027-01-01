# Imagen de nas-sort. Construir desde la raíz del repo:
#   docker build -f docker/Dockerfile -t nas-sort:latest .

FROM node:24-alpine AS frontend
WORKDIR /src
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.14-slim AS runtime
# La versión sale del tag de git (release.yml la pasa con --build-arg).
ARG NASSORT_VERSION=dev
LABEL org.opencontainers.image.title="nas-sort" \
      org.opencontainers.image.description="Ordena librerías de series, anime y películas para Jellyfin sin tocar los originales." \
      org.opencontainers.image.source="https://github.com/GerardUmbert/nas-sort" \
      org.opencontainers.image.version="${NASSORT_VERSION}"
ENV NASSORT_VERSION=${NASSORT_VERSION} \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    NASSORT_MODE=readonly \
    NASSORT_CONFIG_DIR=/config \
    NASSORT_SOURCE=/mnt/user/media \
    NASSORT_DEST=/dest \
    NASSORT_FRONTEND_DIR=/app/frontend \
    NASSORT_PORT=8737 \
    PUID=99 \
    PGID=100 \
    UMASK=002
# ffmpeg solo por ffprobe (análisis de calidad bajo demanda, D-040). tzdata para que la
# comprobación programada use la hora de TZ, que Unraid pasa a cada contenedor (D-051).
RUN apt-get update \
 && apt-get install -y --no-install-recommends gosu ffmpeg tzdata \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY backend/pyproject.toml backend/
COPY backend/nassort backend/nassort
RUN pip install --no-cache-dir ./backend && rm -rf backend
COPY --from=frontend /src/dist /app/frontend
COPY docker/entrypoint.sh /entrypoint.sh
RUN chmod 0755 /entrypoint.sh
EXPOSE 8737
VOLUME ["/config"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8737/health', timeout=4).status == 200 else 1)"
ENTRYPOINT ["/entrypoint.sh"]
CMD ["python", "-m", "nassort.app"]

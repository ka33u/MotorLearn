FROM python:3.12-slim-bookworm AS api
WORKDIR /srv
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY backend/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt && useradd -u 10001 -m motor && mkdir /data && chown motor /data
COPY backend backend
COPY migrations migrations
COPY alembic.ini .
COPY scripts scripts
USER motor
CMD ["uvicorn","backend.main:app","--host","0.0.0.0","--port","8000","--no-access-log"]
FROM api AS worker
USER root
RUN apt-get update && apt-get install --no-install-recommends -y libreoffice-writer libreoffice-calc libreoffice-impress ffmpeg fonts-noto-cjk poppler-utils && rm -rf /var/lib/apt/lists/*
COPY workers workers
USER motor
ENV HOME=/tmp
CMD ["python","-m","workers.run"]
FROM node:22-bookworm-slim AS build
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci
COPY frontend .
RUN npm run build
FROM nginx:1.28-alpine AS web
COPY --from=build /web/dist /usr/share/nginx/html
COPY infrastructure/default.conf /etc/nginx/conf.d/default.conf

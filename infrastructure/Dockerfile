ARG BASE_REGISTRY=
FROM ${BASE_REGISTRY}python:3.12-slim-bookworm AS runtime
WORKDIR /srv
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH="/opt/api/bin:$PATH"
RUN useradd -u 10001 -m motor && mkdir /data && chown motor /data

FROM runtime AS deps
COPY backend/requirements.txt /tmp/requirements.txt
RUN --mount=type=cache,target=/root/.cache/pip --mount=type=bind,source=infrastructure,target=/build \
    python -m venv /opt/api && \
    if [ -d /build/wheelhouse ]; then export PIP_NO_INDEX=1 PIP_FIND_LINKS=/build/wheelhouse; fi && \
    /opt/api/bin/pip install --disable-pip-version-check --timeout 45 -r /tmp/requirements.txt

FROM runtime AS api
COPY --from=deps /opt/api /opt/api
COPY backend backend
COPY migrations migrations
COPY alembic.ini .
COPY scripts scripts
USER motor
CMD ["uvicorn","backend.main:app","--host","0.0.0.0","--port","8000","--no-access-log"]

FROM runtime AS converter
RUN sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources \
    && apt-get -o Acquire::Retries=3 update \
    && apt-get -o Acquire::Retries=3 install --no-install-recommends -y \
        libreoffice-writer libreoffice-calc libreoffice-impress ffmpeg fonts-noto-cjk poppler-utils \
        tesseract-ocr tesseract-ocr-chi-sim tesseract-ocr-eng libgomp1 libstdc++6 \
    && rm -rf /var/lib/apt/lists/*
COPY workers/recognition-requirements.txt /tmp/recognition-requirements.txt
ARG WITH_WHISPER=0
RUN --mount=type=cache,target=/root/.cache/pip --mount=type=bind,source=infrastructure,target=/build \
    if [ "$WITH_WHISPER" = 1 ]; then \
        if [ -d /build/wheelhouse ]; then export PIP_NO_INDEX=1 PIP_FIND_LINKS=/build/wheelhouse; fi; \
        python -m venv /opt/whisper && \
        /opt/whisper/bin/pip install --disable-pip-version-check --timeout 45 --only-binary=:all: -r /tmp/recognition-requirements.txt; \
    fi

FROM converter AS worker
COPY --from=deps /opt/api /opt/api
COPY backend backend
COPY workers workers
USER motor
ENV HOME=/tmp
CMD ["python","-m","workers.run"]
FROM ${BASE_REGISTRY}node:22-bookworm-slim AS build
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend .
RUN npm run build
FROM ${BASE_REGISTRY}nginx:1.28-alpine AS web
COPY --from=build /web/dist /usr/share/nginx/html
COPY infrastructure/default.conf /etc/nginx/conf.d/default.conf

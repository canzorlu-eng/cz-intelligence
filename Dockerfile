FROM node:24-alpine AS web
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim AS base
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
COPY backend/requirements.txt backend/requirements.lock ./
RUN pip install --no-cache-dir -r requirements.txt -c requirements.lock
ENV FACE_MODEL_DIR=/models/buffalo_l PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
ADD --checksum=sha256:80ffe37d8a5940d59a7384c201a2a38d4741f2f3c51eef46ebb28218a7b0ca2f https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_l.zip /tmp/buffalo_l.zip
RUN python -m zipfile -e /tmp/buffalo_l.zip /models/buffalo_l && rm /tmp/buffalo_l.zip && chmod -R a+rX /models
COPY backend/ ./

FROM base AS test
RUN pip install --no-cache-dir pytest pytest-cov
CMD ["pytest", "-q", "--cov=app", "--cov-report=term-missing:skip-covered", "--cov-fail-under=80"]

FROM base AS app
COPY --from=web /web/dist ./static
RUN useradd -r -u 10001 cz
USER cz
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8088", "--no-server-header"]

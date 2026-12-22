# Netrun / single-container deploy: API + built SPA + SQLite
FROM node:20-alpine AS frontend-build
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm install
COPY frontend/ ./
ENV VITE_API_URL=/api/v1
RUN npm run build

FROM python:3.12-slim
WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    libpq5 \
    fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ .
COPY --from=frontend-build /frontend/dist /app/static

ENV PYTHONPATH=/app
ENV PYTHONUNBUFFERED=1
ENV STATIC_DIR=/app/static
ENV DATABASE_URL=sqlite+pysqlite:////data/gno.db
ENV SEED_LIGHT=true
ENV SEED_ON_STARTUP=true
ENV CORS_ORIGINS=*
ENV PORT=8000

RUN mkdir -p /data \
    && sed -i 's/\r$//' /app/entrypoint.sh \
    && chmod +x /app/entrypoint.sh

EXPOSE 8000
VOLUME ["/data"]

HEALTHCHECK --interval=15s --timeout=5s --start-period=60s --retries=20 \
  CMD curl -f "http://127.0.0.1:${PORT:-8000}/health" || exit 1

ENTRYPOINT ["/app/entrypoint.sh"]

FROM node:22-bookworm-slim AS node

FROM python:3.12-slim-bookworm

COPY --from=node /usr/local/ /usr/local/
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir -e '.[production]'

COPY dashboard/package.json dashboard/package-lock.json ./dashboard/
RUN npm --prefix dashboard ci --omit=dev

COPY dashboard ./dashboard
COPY scripts ./scripts
COPY docs ./docs
COPY artifacts/models/production ./models

ENV CAFECASTER_DB_PATH=/app/data/cafecaster.duckdb \
    CAFECASTER_MODEL_DIR=/app/models \
    CAFECASTER_FORECAST_PATH=/app/data/forecast/latest.json \
    CAFECASTER_ALLOW_TRAINING=false \
    PYTHONUNBUFFERED=1

EXPOSE 3000
CMD ["python", "scripts/railway_service.py"]

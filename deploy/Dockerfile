# syntax=docker/dockerfile:1
FROM node:24-bookworm-slim AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
ENV VITE_API_BASE_URL=/api VITE_ENABLE_DEMO_LOGIN=false
RUN npm run build

FROM python:3.12-slim-bookworm AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OMP_NUM_THREADS=1 \
    APP_ENV=production ENABLE_DEMO_ACCOUNTS=false ENABLE_ADMIN_RETRAIN=false
WORKDIR /app
RUN groupadd --gid 10001 app && useradd --uid 10001 --gid 10001 --no-create-home app
COPY deploy/requirements.txt /app/deploy/requirements.txt
RUN pip install --no-cache-dir -r deploy/requirements.txt
COPY src/ src/
COPY api/ api/
COPY db/ db/
COPY scripts/ scripts/
COPY alembic/ alembic/
COPY alembic.ini ./
COPY config/ config/
COPY data_T5/cross_league_transfers_2018_2024.csv data_T5/cross_league_transfers_2018_2024.csv
COPY data_T5/big5_player_master_2018_2024.csv data_T5/big5_player_master_2018_2024.csv
COPY data/processed/feature_dataset.csv data/processed/feature_dataset.csv
COPY --from=frontend /build/dist/ frontend/dist/
# Build a Linux-qualified artifact; importing or serving auth is not needed here.
RUN python -m src.models.release > /app/qualification.json \
    && mkdir -p /app/logs /app/evaluation \
    && chown app:app /app/logs /app/evaluation
USER 10001:10001
EXPOSE 10000
CMD ["python", "-m", "scripts.production", "serve"]

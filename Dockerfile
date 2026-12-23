FROM node:22-alpine AS assets
WORKDIR /build/assets
COPY assets/package.json assets/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY assets ./
COPY apps/web /build/apps/web
RUN npm run build

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    COVERAGE_FILE=/tmp/.coverage \
    HYPOTHESIS_STORAGE_DIRECTORY=/tmp/hypothesis \
    MYPY_CACHE_DIR=/tmp/mypy \
    RUFF_CACHE_DIR=/tmp/ruff \
    ASSETS_DIR=/opt/assets

WORKDIR /app
COPY requirements.txt requirements-dev.txt ./
RUN pip install --no-cache-dir -r requirements-dev.txt
COPY . .
COPY --from=assets /build/assets/dist /opt/assets

RUN useradd --create-home app
USER app

CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000"]

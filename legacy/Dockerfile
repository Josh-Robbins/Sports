FROM node:22-bookworm-slim AS frontend-build

WORKDIR /app/frontend

COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/ ./
ARG VITE_API_BASE_URL=""
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL
RUN npm run build


FROM python:3.13-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    OFFICIAL_CBB_APP_ENV=production

RUN groupadd --gid 10001 app \
    && useradd --uid 10001 --gid 10001 --create-home --home-dir /home/app app

WORKDIR /app

COPY README.md pyproject.toml ./
COPY src ./src
COPY --from=frontend-build /app/frontend/dist/client ./src/official_cbb/static/dashboard-app

RUN python -m pip install --upgrade pip \
    && python -m pip install --no-cache-dir . \
    && mkdir -p /app/data/snapshots /tmp/official-cbb \
    && chown -R app:app /app /tmp/official-cbb

EXPOSE 8000
VOLUME ["/app/data"]

USER 10001:10001

CMD ["uvicorn", "official_cbb.app:app", "--host", "0.0.0.0", "--port", "8000"]

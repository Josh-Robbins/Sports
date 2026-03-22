FROM node:22-bookworm-slim AS frontend-build

WORKDIR /app/frontend

COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/ ./
RUN npm run build


FROM python:3.13-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    OFFICIAL_CBB_APP_ENV=production

WORKDIR /app

COPY README.md pyproject.toml ./
COPY src ./src
COPY --from=frontend-build /app/frontend/dist/client ./src/official_cbb/static/dashboard-app

RUN python -m pip install --upgrade pip \
    && python -m pip install --no-cache-dir .

RUN mkdir -p /app/data/snapshots

EXPOSE 8000
VOLUME ["/app/data"]

CMD ["uvicorn", "official_cbb.app:app", "--host", "0.0.0.0", "--port", "8000"]

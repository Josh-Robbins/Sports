FROM python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:0.12.5 /uv /usr/local/bin/uv

WORKDIR /app

# Install dependencies before the source so the layer cache survives edits.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY src ./src
RUN uv sync --frozen --no-dev --no-editable \
 && useradd --uid 10001 --create-home worker \
 && mkdir -p /app/data/snapshots \
 && chown -R worker:worker /app/data

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    LIVE_SNAPSHOT_DIR=/app/data/snapshots

# No port. The worker listens to Postgres and holds an advisory lock per job.
ENTRYPOINT ["python", "-m", "live_worker"]
CMD ["daemon"]
USER worker:worker

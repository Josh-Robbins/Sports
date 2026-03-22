# Deployment Runbook

This is the production-facing checklist for getting the current backend plus frontend stack ready for Docker deployment.

## Deployment Goal

Run the application as a two-service Docker stack:

- `official-cbb-api`: FastAPI plus the baked frontend bundle
- `official-cbb-watch-poller`: one scheduler/poller process

The compose topology already exists in `compose.yaml`.

## Current Readiness Status

Ready now:

- backend tests pass
- frontend typecheck and production build pass
- Dockerfile builds both frontend and runtime stages
- compose topology separates API and poller responsibilities
- persistent application data is mounted under `/app/data`

Still required before calling deployment production-ready:

- execute a real `docker compose up --build` smoke test
- verify the frontend bundle is served correctly from the runtime container
- verify container health and shared-volume behavior on the target host
- verify reverse proxy and TLS setup if this will be internet-facing

## Core Production Rules

- official bracket/results/team stats remain authoritative
- lineup effects remain inferred unless explicit official championship reporting exists
- web containers should keep `OFFICIAL_CBB_WATCH_SCHEDULER_ENABLED=false` in multi-container deployments
- exactly one poller/scheduler process should be active per environment

## Prerequisites

- Docker installed and available on `PATH`
- Docker Compose support available through `docker compose`
- enough disk for persistent SQLite data and snapshot files
- outbound network access to NCAA and ESPN public endpoints

## Compose Services

### `official-cbb-api`

Purpose:

- serves API
- serves baked frontend bundle
- reads shared SQLite database and snapshots

Important env:

- `OFFICIAL_CBB_APP_ENV=production`
- `OFFICIAL_CBB_DB_PATH=/app/data/official_cbb.sqlite3`
- `OFFICIAL_CBB_SNAPSHOTS_DIR=/app/data/snapshots`
- `OFFICIAL_CBB_WATCH_SCHEDULER_ENABLED=false`

### `official-cbb-watch-poller`

Purpose:

- runs due watches
- avoids duplicating scheduler jobs in the API container

Important env:

- `OFFICIAL_CBB_APP_ENV=production`
- `OFFICIAL_CBB_DB_PATH=/app/data/official_cbb.sqlite3`
- `OFFICIAL_CBB_SNAPSHOTS_DIR=/app/data/snapshots`
- `OFFICIAL_CBB_WATCH_SCHEDULER_ENABLED=true`

## First Deployment Checklist

1. Build and start the stack.

```powershell
docker compose up --build -d
```

2. Confirm both services are healthy or running.

```powershell
docker compose ps
docker compose logs --tail=200 official-cbb-api
docker compose logs --tail=200 official-cbb-watch-poller
```

3. Check the API health endpoint.

```powershell
curl http://127.0.0.1:8000/healthz
```

4. Check stream/watch health.

```powershell
curl http://127.0.0.1:8000/stream-health
```

5. Check readiness for a real tournament season.

```powershell
curl "http://127.0.0.1:8000/source-coverage/readiness?season=2026"
```

6. Check the bracket API and dashboard route.

```powershell
curl "http://127.0.0.1:8000/bracket"
curl http://127.0.0.1:8000/dashboard
```

## Release Validation Checklist

- `uv run pytest`
- `uv run ruff check .`
- `cmd /c npm run typecheck`
- `cmd /c npm run build`
- `docker compose up --build -d`
- `/healthz` returns success
- `/dashboard` renders from the containerized app
- `/bracket` returns data in the expected frontend shape
- `/source-coverage/readiness` matches expected season state
- poller logs show normal due-watch execution without duplicate scheduler behavior

## Production Risks To Watch

### Docker Not Installed

If `docker` is missing from `PATH`, the compose smoke test cannot be completed.

This was the blocker in the last local validation pass on `2026-03-22`.

### Shared Volume Problems

If the API and poller do not share the same `/app/data` volume:

- watch runs may not update the same SQLite database
- snapshots may be written in one container and missing in the other

### Overclaiming Lineup Truth

Do not deploy wording that implies official nationwide injury coverage.

The production promise is:

- official tournament truth from NCAA
- shared coverage from ESPN
- inferred lineup context from public participation data

## Recommended Next Infrastructure Tasks

1. Add reverse proxy docs for the chosen production host.
2. Add TLS and domain routing steps.
3. Add persistent volume backup and restore steps.
4. Add log collection and crash-restart monitoring.
5. Add a post-deploy smoke script that checks the key endpoints automatically.

## Suggested Production Sign-Off

Call the app Docker-ready only after all of the following are true:

- local validations pass
- compose build succeeds
- compose services start correctly
- dashboard and API both load from the runtime container
- the poller updates shared data without duplication
- user-facing wording stays aligned with the honest product definition

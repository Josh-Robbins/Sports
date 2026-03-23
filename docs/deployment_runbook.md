# Deployment Runbook

This is the production-facing checklist for getting the current backend plus frontend stack ready for Docker deployment.

## Deployment Goal

Run the application as a two-service Docker stack:

- `official-cbb-api`: FastAPI plus the baked frontend bundle
- `official-cbb-watch-poller`: one scheduler/poller process

The compose topology already exists in `compose.yaml` for local use and in
`compose.prod.yaml` for the Traefik-backed VPS deployment.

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
- verify `ncaa.covalentdesigns.com` DNS resolves to the VPS edge before cutover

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

## Traefik Production Routing

The production compose file assumes the VPS already has the external Docker
network `edge-covalentdesigns` available for Traefik-attached services.

The `official-cbb-api` service in `compose.prod.yaml`:

- joins `edge-covalentdesigns`
- advertises itself to Traefik on internal port `8000`
- routes `ncaa.covalentdesigns.com` on both `web` and `websecure`
- applies the existing `cloudflare-aop@file` TLS options on the secure router
- runs with a read-only root filesystem, `tmpfs` at `/tmp`, dropped Linux capabilities, and `no-new-privileges:true`

The app root redirects to `/dashboard`, so the host opens the user-facing board
instead of the JSON health payload.

The Docker image itself now runs as an unprivileged user (`uid/gid 10001`),
which aligns with OWASP Docker guidance for least-privilege containers.

## Preferred Deployment Path

From this Windows workstation, prefer the repo script:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\deploy-vps.ps1
```

That script:

- creates a minimal archive with only the files needed to build the image
- uploads and extracts it on the VPS under `/home/dev/apps/official-cbb`
- repairs the named volume ownership for the non-root runtime user
- rebuilds and restarts the production stack
- verifies `/healthz`, `/`, `/stream-health`, and `/client-state`
- optionally seeds watches, syncs the target tournament season, and runs due watches once

## Docker Host Backup And Restore

For the whole VPS Docker footprint, use the server scripts:

- [docker-host-backup.sh](C:\Users\joshr\Documents\dev\Sports\scripts\docker-host-backup.sh)
- [docker-host-restore.sh](C:\Users\joshr\Documents\dev\Sports\scripts\docker-host-restore.sh)

The backup script captures:

- `/opt/traefik`
- `/opt/sites`
- `/home/dev/apps`
- every named Docker volume on the host
- Docker metadata for containers, volumes, and networks

Suggested install location on the VPS:

```powershell
/home/dev/server-admin/docker-host-backup.sh
/home/dev/server-admin/docker-host-restore.sh
```

Suggested backup root:

```powershell
/home/dev/backups/docker-host
```

The backup output includes bind-archive tarballs, volume tarballs, container
and volume metadata, plus a `SHA256SUMS` file. The restore script requires
`--force`, stops the existing stacks, restores bind paths and volumes, and then
starts Traefik, the static site, and the NCAA stack in order.

## First Deployment Checklist

1. Confirm DNS for `ncaa.covalentdesigns.com` points at the VPS edge.

2. Build and start the Traefik-backed stack on the host.

```powershell
docker compose -f compose.prod.yaml up --build -d
```

Before the first hardened deploy on an existing volume, ensure the named volume
is writable by the non-root app user:

```powershell
docker volume create official-cbb_official-cbb-data
docker run --rm -v official-cbb_official-cbb-data:/data alpine:3.22 sh -c "chown -R 10001:10001 /data"
```

3. Confirm both services are healthy or running.

```powershell
docker compose -f compose.prod.yaml ps
docker compose -f compose.prod.yaml logs --tail=200 official-cbb-api
docker compose -f compose.prod.yaml logs --tail=200 official-cbb-watch-poller
```

4. Check the API health endpoint from inside the VPS or through the routed host.

```powershell
curl http://127.0.0.1:8000/healthz
curl https://ncaa.covalentdesigns.com/healthz
```

5. Check that the host root lands on the dashboard.

```powershell
curl -I https://ncaa.covalentdesigns.com/
```

6. Check stream/watch health.

```powershell
curl https://ncaa.covalentdesigns.com/stream-health
```

7. Check readiness for a real tournament season.

```powershell
curl "https://ncaa.covalentdesigns.com/source-coverage/readiness?season=2026"
```

8. Check the bracket API and dashboard route.

```powershell
curl "https://ncaa.covalentdesigns.com/bracket"
curl https://ncaa.covalentdesigns.com/dashboard
```

## Release Validation Checklist

- `uv run pytest`
- `uv run ruff check .`
- `cmd /c npm run typecheck`
- `cmd /c npm run build`
- `docker compose -f compose.prod.yaml up --build -d`
- `/healthz` returns success
- `/` redirects to `/dashboard`
- `/dashboard` renders from the containerized app
- `/bracket` returns data in the expected frontend shape
- `/source-coverage/readiness` matches expected season state
- poller logs show normal due-watch execution without duplicate scheduler behavior
- API and poller containers run without root privileges
- API and poller containers start with read-only root filesystems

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
2. Add DNS verification and TLS/domain cutover steps.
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

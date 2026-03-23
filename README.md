# NCAA + ESPN CBB Data Store

Small, portable storage for men's college basketball data using stable, no-key, year-round sources:

- `NCAA.com` and NCAA tournament feeds for official bracket, results, and tournament stat truth
- ESPN public site APIs for year-round team directory, scoreboard, rankings, and news
- inferred lineup context from public participation trends, minutes drops, missed games, and recent box scores
- optional manual snapshots for one-off verification when needed

The system keeps two layers separate:

- `raw document snapshots`: what an official source actually published
- `normalized facts`: teams, players, rosters, games, stats, bracket structure, and availability reports when public
- `derived model context`: bounded lineup adjustments inferred from stable public participation data

That keeps the data auditable, reliable, and easy to use for later modeling.

## Python Setup

Development:

```powershell
uv sync --group dev
```

Production or lightweight runtime:

```powershell
uv sync --no-group dev
```

Frontend development:

```powershell
Set-Location .\frontend
cmd /c npm install
cmd /c npm run dev
```

Run commands inside the project environment:

```powershell
uv run python -m official_cbb.cli --db .\data\official_cbb.sqlite3 list-sources
uv run pytest
uv run ruff check .
```

Run the API locally:

```powershell
uv run uvicorn official_cbb.app:app --reload
```

Open the interactive dashboard:

```text
http://127.0.0.1:8000/dashboard
```

## Docker

Build and run the production stack:

```powershell
docker compose up --build
```

The compose file starts two services:

- `official-cbb-api`: FastAPI plus the baked frontend bundle on port `8000`
- `official-cbb-watch-poller`: a separate background poller so the web container does not duplicate scheduler jobs

Persistent data lives in the named volume mounted at `/app/data`. The production container rewrites the default paths to:

- `OFFICIAL_CBB_DB_PATH=/app/data/official_cbb.sqlite3`
- `OFFICIAL_CBB_SNAPSHOTS_DIR=/app/data/snapshots`

For a single-container deployment, you can run only the API image and leave
`OFFICIAL_CBB_WATCH_SCHEDULER_ENABLED=true`. For multi-instance web deployments, keep the scheduler disabled on web containers and run one dedicated poller process.

For the VPS behind Traefik, use the production compose file instead:

```powershell
docker compose -f compose.prod.yaml up --build -d
```

That production stack:

- keeps the API container internal to Docker instead of publishing host port `8000`
- joins the existing `edge-covalentdesigns` network for Traefik
- routes `ncaa.covalentdesigns.com` to the API service on internal port `8000`
- leaves the dedicated poller off the Traefik network because it does not need to be internet-facing

The app root now redirects to `/dashboard`, so opening `https://ncaa.covalentdesigns.com` lands on the UI while health checks stay available at `/healthz`.

Production hardening in this stack includes:

- unprivileged runtime user inside the image
- `read_only: true` with `tmpfs` mounted at `/tmp`
- `no-new-privileges:true`
- all Linux capabilities dropped at runtime
- bounded JSON-file container logs for safer disk usage

For repeat deployments from this Windows workstation, use:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\deploy-vps.ps1
```

That script packages only the build-relevant files, uploads them to the VPS,
repairs the named volume permissions for the non-root container user, rebuilds
the production stack, and warms the live app by default. Use `-SkipWarmup` if
you only want the deploy and verification steps.

For host-level Docker backups on the VPS, the repo also includes:

- [docker-host-backup.sh](C:\Users\joshr\Documents\dev\Sports\scripts\docker-host-backup.sh)
- [docker-host-restore.sh](C:\Users\joshr\Documents\dev\Sports\scripts\docker-host-restore.sh)

These back up the Docker host bind-mounted configuration paths plus named
volumes, including Traefik config/certs, site config, app deploy directories,
and persistent Docker volume data. The restore script is intentionally guarded
behind `--force` because it stops stacks and overwrites live host state.

## Quick Start

Initialize the database and seed the shared sources:

```powershell
uv run python -m official_cbb.cli --db .\data\official_cbb.sqlite3 init-db
uv run python -m official_cbb.cli --db .\data\official_cbb.sqlite3 seed-sources
uv run python -m official_cbb.cli --db .\data\official_cbb.sqlite3 list-sources
```

Capture an official page snapshot:

```powershell
uv run python -m official_cbb.cli --db .\data\official_cbb.sqlite3 fetch-snapshot `
  --source ncaa `
  --url https://www.ncaa.com/march-madness-live/bracket `
  --title "Official NCAA Bracket"
```

Sync the official NCAA tournament feeds:

```powershell
uv run python -m official_cbb.cli --db .\\data\\official_cbb.sqlite3 sync-ncaa-tournament `
  --season 2026 `
  --ncaa-season-year 2025
uv run python -m official_cbb.cli --db .\\data\\official_cbb.sqlite3 list-tournaments
uv run python -m official_cbb.cli --db .\\data\\official_cbb.sqlite3 list-tournament-games --season 2026
```

Start the shared NCAA plus ESPN watch stream:

```powershell
uv run python -m official_cbb.cli --db .\\data\\official_cbb.sqlite3 seed-year-round-watches
uv run python -m official_cbb.cli --db .\\data\\official_cbb.sqlite3 add-watch `
  --source ncaa `
  --url https://www.ncaa.com/march-madness-live/bracket `
  --label "Official NCAA bracket page" `
  --watch-type bracket `
  --poll-interval-minutes 30
uv run python -m official_cbb.cli --db .\\data\\official_cbb.sqlite3 run-due-watches --limit 10
uv run python -m official_cbb.cli --db .\\data\\official_cbb.sqlite3 list-watches
uv run python -m official_cbb.cli --db .\\data\\official_cbb.sqlite3 list-watch-runs
uv run python -m official_cbb.cli --db .\\data\\official_cbb.sqlite3 stream-health
uv run python -m official_cbb.cli --db .\\data\\official_cbb.sqlite3 create-checkpoint --label "Current official state"
uv run python -m official_cbb.cli --db .\\data\\official_cbb.sqlite3 list-checkpoints
```

## Developer Commands

Run tests:

```powershell
uv run pytest
```

Lint:

```powershell
uv run ruff check .
```

Frontend production check:

```powershell
Set-Location .\frontend
cmd /c npm run check
```

## API Endpoints

- `GET /healthz`
- `GET /stream-health`
- `POST /stream/refresh`
- `GET /sources`
- `GET /snapshots`
- `POST /snapshots/fetch`
- `GET /teams`
- `POST /teams`
- `GET /watches`
- `POST /watches`
- `GET /watch-runs`
- `POST /watches/run-due`
- `POST /watches/{watch_id}/run`
- `POST /watches/seed-team-seasons`
- `POST /watches/seed-year-round`
- `GET /checkpoints`
- `POST /checkpoints`
- `GET /checkpoints/{checkpoint_id}`
- `GET /tournaments`
- `GET /tournaments/{season}`
- `POST /tournaments/sync`
- `GET /tournaments/{season}/games`
- `GET /tournaments/{season}/team-stats`
- `GET /bracket`
- `GET /source-coverage/readiness`
- `GET /dashboard`

## Security Notes

- browser-facing security headers are applied by middleware
- bounded query and request validation is enforced through FastAPI and Pydantic
- official-source host allowlists are enforced before snapshot ingestion
- watch fetches are restricted to registered trusted hosts and do not follow redirects
- named checkpoints make current official watch state reusable for replayable tests
- dashboard users can trigger a full official refresh without leaving the frontend
- OpenAPI docs remain available at `/docs`
- source coverage should be treated as the launch gate via `/source-coverage/readiness`; it is only ready when NCAA and ESPN are registered, the shared core watches are configured, and every tournament team has both tournament stats and derived lineup context
- lineup adjustments are production-honest signals, not nationwide official injury truth; official results stay authoritative while lineup effects remain inferred unless explicit championship reporting is available

## Source Strategy

- `NCAA` is the official source of truth for bracket structure, tournament results, and tournament team stats.
- `ESPN` is the shared no-key year-round layer for team directory coverage, scoreboard checks, rankings, and news.
- team-by-team school-site discovery is not part of the production default path, because it does not scale reliably across unknown future tournament fields.

## Docs

- [Feature Source Map](docs/feature_source_map.md)
- [Schema Notes](docs/schema_notes.md)
- [AI Handoff](docs/ai_handoff.md)
- [Deployment Runbook](docs/deployment_runbook.md)

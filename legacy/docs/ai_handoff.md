# AI Handoff

This document is the safe starting point for the next AI or engineer touching this repo.

## Current Product Definition

Ship this as an `NCAA + ESPN bracket engine with inferred lineup context`.

That means:

- `NCAA` is the official source of truth for tournament bracket structure, results, and tournament team stats.
- `ESPN` is the shared year-round layer for directory coverage, scoreboard checks, rankings, and news.
- lineup impact is a `bounded inferred signal`, not nationwide official injury truth
- official results always override model output

Do not reframe the product as having a nationwide official injury feed unless a real shared public source is implemented and documented.

## Settled Constraints

These are intentional and should not be “simplified” away in a future pass.

- Do not claim lineup adjustments are official unless the source is explicit championship reporting.
- Do not require team-by-team school-site scraping for production readiness.
- Do not make lineup adjustments large enough to dominate the model.
- Do not block launch on a free nationwide official injury feed that does not exist in practice.
- Do not re-enable the watch scheduler inside the web container in multi-service Docker deployments.

## Current Backend Truth

### Lineup Engine

The inferred lineup engine is implemented in:

- `src/official_cbb/services.py`
- `src/official_cbb/store.py`
- `src/official_cbb/tournament.py`

Current behavior:

- every tournament team should receive a `team_lineup_context` snapshot
- signal modes are `neutral`, `inferred`, `official`, or `mixed`
- official notes, when present, are used directly
- otherwise the engine infers lineup stress from recent final-game participation, missed games, and minutes drops
- lineup adjustments are capped so they only nudge probabilities

Important contract:

- `availability_reports` remains conservative and is still for public status reports
- inferred lineup logic is stored in `derived_feature_snapshots`
- `source-coverage/readiness` now expects tournament teams to have lineup context snapshots, even when those snapshots are neutral

### Frontend Contract

The frontend currently expects:

- `/bracket`
- `/bracket/evaluation`
- `/source-coverage/readiness`
- `/stream-health`
- `/dashboard`

Forecast explanations may mention lineup signal, but they must stay honest:

- inferred signals should say they come from public participation trends or recent box scores
- official signals should say they come from official championship reporting

Related frontend file:

- `frontend/src/components/detail-panel.tsx`

## Files Future AI Should Read First

- `README.md`
- `docs/feature_source_map.md`
- `docs/schema_notes.md`
- `docs/deployment_runbook.md`
- `src/official_cbb/services.py`
- `src/official_cbb/tournament.py`
- `tests/test_store.py`
- `tests/test_app.py`

## Validation Commands

Run these before calling a backend/frontend change complete:

```powershell
uv run pytest
uv run ruff check .
Set-Location .\frontend
cmd /c npm run typecheck
cmd /c npm run build
```

For Docker validation, also run:

```powershell
docker compose up --build -d
docker compose ps
docker compose logs --tail=200
```

Then hit:

- `GET /healthz`
- `GET /stream-health`
- `GET /source-coverage/readiness?season=<season>`
- `GET /bracket`
- `GET /dashboard`

## Known Current State

As of `2026-03-22`:

- backend tests pass
- frontend typecheck/build pass
- Docker compose smoke test is still pending from within this shell because `docker` was not available on `PATH`

This is an environment blocker, not a confirmed app failure.

## Best Next Steps

1. Run the pending Docker compose smoke test on a machine or shell with Docker available.
2. Verify the baked frontend bundle is served correctly by the production API container.
3. Verify the API container and poller container share the same persistent volume correctly.
4. Add deployment-specific env documentation for the actual target host if production infra differs from local compose.
5. Add release smoke tests for the live dashboard route after container boot.

## Safe Areas To Extend

- stronger inferred lineup heuristics as long as they remain bounded and honest
- more explicit frontend explanations of signal confidence
- production observability, health checks, and deployment automation
- deployment docs, reverse proxy docs, TLS, backups, and recovery procedures

## High-Risk Areas

Be careful in these areas because small changes can silently break the product definition.

- changing wording from `inferred` to `official`
- increasing lineup adjustment caps without recalibration
- changing `/bracket` response shape without updating the frontend
- moving scheduler responsibility back into the web container
- changing readiness semantics without updating tests and docs

# VPS deployment

This repository is the replacement Go API, React frontend and Python worker. It is
not an in-place update of the old FastAPI/SQLite application. No production
deployment is performed by the cleanup or by the CI workflow.

## Before cutover

Read the private `VPS_AI_OPERATIONS_GUIDE.md` if it has been supplied locally. It is
excluded from Git and Docker contexts. Inspect the current server before applying
its dated inventory. The recorded existing NCAA stack is `official-cbb` at
`/home/dev/apps/official-cbb/compose.prod.yaml`, serving `ncaa.covalentdesigns.com`.
Do not overwrite that directory, rename its Compose project or reuse its volumes.

Keep its release/configuration and a consistent backup of its SQLite data for
rollback. This release uses a fresh Postgres database; it does not migrate old
predictions or ingestion history. Browser brackets stay in the same browser and
origin, but depend on matching season and bracket IDs in the new source data.

1. Select a reviewed commit whose CI checks, including Postgres integration and
   container startup, pass. Record the commit and built image IDs/digests.
2. Prepare a separate release directory. Copy `.env.example` to `.env`, restrict
   permissions (`chmod 600 .env`) and set three independent secrets. Use
   `openssl rand -hex 32` for the database password and session key; hexadecimal
   avoids URL-encoding problems. Set the operator password and intended season.
3. Verify available disk/RAM and the existing route, Cloudflare Full (strict),
   Origin CA coverage and Authenticated Origin Pulls. No database or API host
   ports are published by the VPS configuration.
4. Prepare a dedicated `ncaa-live-edge` network and persist its membership in the
   existing Traefik Compose configuration. Attach Traefik only, not its Docker
   socket proxy. The application uses its own security headers; do not add shared
   CSP middleware without checking that it preserves this application's behavior.
5. Stage under an unused hostname with matching TLS coverage before cutover.
   Never run two enabled Traefik routers for the production hostname. When ready,
   disable the old route and enable the new route as one planned cutover. Preserve
   the old application and data for rollback.

## Build and launch (VPS Bash)

Run in the new release directory. `LIVE_IMAGE_TAG` should identify the reviewed
commit. The build generates all protobuf contracts inside Docker.

```bash
export LIVE_IMAGE_TAG=REVIEWED_COMMIT
docker compose -p ncaa-live -f compose.yaml -f compose.vps.yaml config --quiet
docker compose -p ncaa-live -f compose.yaml -f compose.vps.yaml build
docker compose -p ncaa-live -f compose.yaml -f compose.vps.yaml up -d --wait --wait-timeout 180
docker compose -p ncaa-live -f compose.yaml -f compose.vps.yaml ps
docker compose -p ncaa-live -f compose.yaml -f compose.vps.yaml logs --tail=100 api worker
```

The one-shot `seed` service creates/migrates the Ent schema and source schedules.
It does **not** install fictional sample games. API and worker start after it
succeeds. The API consumes durable worker outputs through `LISTEN live_outputs`;
startup/reconnect scans and a one-minute recovery scan cover interrupted delivery.
Deploy a single API replica: its event hub and materialization are process-local.

Postgres stays on the internal backend network. The worker also has an egress
network to fetch NCAA/ESPN data. Its snapshots persist in the `snapshots` volume;
database state persists in `pgdata`. API and worker run without root, with read-only
root filesystems. Container logs rotate at 10 MB, keeping three files.

Check `/readyz` over the intended HTTPS hostname, then exercise the board, news,
game detail, saved picks and operator login/refresh. `/healthz` tests process
liveness; `/readyz` additionally checks database connectivity and frontend files.
Container health alone does not prove the external feeds succeeded: confirm the
ingest outcomes in `/ops` and that real games arrived. SSE `/live` must bypass
proxy buffering and caching; also bypass CDN caching for `/live.v1.*`, `/rpc*`,
`/healthz` and `/readyz`. Leave idle streams open beyond the 60-second keep-alive.

## Backup and recovery

From the release directory, make a consistent database dump into a protected
backup directory. Keep an encrypted/off-host copy of it and the deployment
configuration and secrets. Monitor snapshot volume growth and archive snapshots
according to an explicit retention policy; this release does not delete history.

```bash
umask 077
mkdir -p backups
docker compose -p ncaa-live exec -T postgres pg_dump -U live -d live -Fc > "backups/live-$(date +%Y%m%d-%H%M%S).dump"
```

Test restoration into a **separate, empty** Postgres database with
`pg_restore --exit-on-error --no-owner --no-privileges -U live -d RESTORE_DATABASE`.
Do not restore over the running production database. Back up the snapshots volume
separately if source payload history is required.

For application rollback, select the saved application images and matching
configuration, reconcile the same `ncaa-live` Compose project, and verify health
and the public routes. Ent currently applies additive schema migrations at startup;
confirm the previous application is compatible before rollback. For initial
cutover rollback, disable the new route and restore the preserved `official-cbb`
route. Never run `down -v`, prune volumes or copy files over the old database.

## Local Docker testing

```bash
docker compose -f compose.yaml -f compose.local.yaml up --build --wait
```

This binds only `127.0.0.1:8080` and uses development cookies for local HTTP.
The VPS overlay always uses production cookies and HTTPS ingress.

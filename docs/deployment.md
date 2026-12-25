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
servercheap-naming-check --compose -p ncaa-live -f /opt/sites/ncaa-live/compose.yaml -f /opt/sites/ncaa-live/compose.vps.yaml --env-file /opt/sites/ncaa-live/.env
docker compose -p ncaa-live -f compose.yaml -f compose.vps.yaml config --quiet
docker compose -p ncaa-live -f compose.yaml -f compose.vps.yaml build
docker compose -p ncaa-live -f compose.yaml -f compose.vps.yaml up -d --wait --wait-timeout 180
docker compose -p ncaa-live -f compose.yaml -f compose.vps.yaml ps
docker compose -p ncaa-live -f compose.yaml -f compose.vps.yaml logs --tail=100 api worker
servercheap-naming-check
```

Stop if the naming preflight fails; use the exact project, Compose files and
environment file shown above. After deployment, run the full
`servercheap-naming-check` audit (with `sudo` when the account lacks Docker
access). The VPS naming policy is `/etc/servercheap/NAMING.md`, with the registry
in `/etc/servercheap/naming.json`. The stack sets explicit `container_name`
entries: `ncaa-db-v1` (`postgres`), `ncaa-api-v1` (`api`), `ncaa-worker-v1`
(`worker`) and the one-shot `ncaa-seed-v1` (`seed`). The `ncaa-live` project name
and the existing network and volume names are registered compatibility
exceptions; do not rename them.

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

### 2026-12-24 — initial production cutover to ncaa-live

- **Hostname and DNS:** `ncaa.covalentdesigns.com` uses the existing proxied Cloudflare A record to `65.75.201.112`. No DNS change was needed. Zone SSL mode is Full (strict), Authenticated Origin Pulls is on, and the origin certificate covers `*.covalentdesigns.com` and `covalentdesigns.com` until 2041-03-11.
- **Release directory:** `/opt/sites/ncaa-live` (deployed source archive, not a Git worktree). The archive from local commit `8a40531` had SHA-256 `8fa6fc9b87f9439e63f12a073e7660cff41baacdb866fcbd9b2ca5248299e237`. The deployed `compose.yaml` also passes `LIVE_OPERATOR_PASSWORD` to the `seed` service, because the seed binary requires it in production.
- **Compose project and files:** project `ncaa-live`, `/opt/sites/ncaa-live/compose.yaml` plus `/opt/sites/ncaa-live/compose.vps.yaml`.
- **Images:** `ncaa-live-api:8a40531` (image ID `sha256:4acedf3e9e66ffb9f7361c7d8bd661fd82a7e40804ea01e0fa85002391b1b950`) and `ncaa-live-worker:8a40531` (image ID `sha256:e67ea15599b6077f4a0a3e3e0c9bc187cb70454ca53b512236fdd56212ac15ba`).
- **Running services:** `postgres` (17-alpine, healthy), `api` (healthy, port 8080 internal only) and `worker`; the one-shot `seed` exited 0. No host ports are published.
- **Networks:** `ncaa-live-edge` (Traefik and `api`), `ncaa-live_backend` (internal; `postgres`, `seed`, `api`, `worker`) and `ncaa-live_egress` (`worker`). `/opt/traefik/docker-compose.yml` now attaches `traefik` to `ncaa-live-edge`; the previous file is saved as `/opt/traefik/docker-compose.yml.bak.ncaa-20261224`.
- **Secrets:** generated on the VPS and stored only in `/opt/sites/ncaa-live/.env` (mode 600, owned by `dev`).
- **Persistent data:** volumes `ncaa-live_pgdata` and `ncaa-live_snapshots`.
- **Cutover:** the old `official-cbb` stack was stopped; its containers and `official-cbb_official-cbb-data` volume are preserved. Its SQLite database was backed up first to `/home/dev/backups/official-cbb/official_cbb-20261224-072003.sqlite3` (SHA-256 `766d72a81b63ae9636ff093f571b302e4740622304c28eb46d41d49a91ebcfdb`).
- **Checks performed:** HTTPS `/`, `/readyz`, `/healthz`, SPA routes, hashed asset caching, HTTP-to-HTTPS redirect, missing-asset 404, Connect-RPC `GetBoard`, `GetGame`, `GetNews`, `GetModelSummary`, `GetOpsState`, `OpenStream`, SSE `/live` with a 60-second keep-alive, operator login, wrong-password 401 and unauthenticated write 403. The worker completed three ingest runs (`ncaa-bracket`, `ncaa-stats`, `espn-news`, all outcome `updated`) and one model run (63 predictions applied). Existing sites on the shared Traefik were checked before and after the proxy reload.
- **Rollback:** stop `ncaa-live` (`docker compose -p ncaa-live -f compose.yaml -f compose.vps.yaml stop`), start `official-cbb` (`docker compose -p official-cbb -f /home/dev/apps/official-cbb/compose.prod.yaml start`), and verify `https://ncaa.covalentdesigns.com/`. To remove the new proxy membership, restore `/opt/traefik/docker-compose.yml.bak.ncaa-20261224` and reconcile the `traefik` service. Keep the new volumes unless the rollback is permanent.
- **Pending:** the VPS reports a reboot-required flag. Plan OS updates and a reboot for a maintenance window with backup and access checks.

### 2026-12-25 — VPS naming cleanup and UI deploy

- **Naming policy:** The VPS enforces `/etc/servercheap/NAMING.md`, with the registry in `/etc/servercheap/naming.json`. Persistent containers use the `v1` generation names: `ncaa-db-v1` (`postgres`), `ncaa-api-v1` (`api`), `ncaa-worker-v1` (`worker`) and the one-shot `ncaa-seed-v1` (`seed`). `compose.yaml` sets these as explicit `container_name` entries. The Compose project stays `ncaa-live`; existing networks (`ncaa-live-edge`, `ncaa-live_backend`, `ncaa-live_egress`) and volumes (`ncaa-live_pgdata`, `ncaa-live_snapshots`) are approved compatibility exceptions and keep their names.
- **Shared VPS layout:** Sites are under `/opt/sites/<app>`. Traefik is at `/opt/traefik` with containers `traefik-v1` and `traefik-socket-v1`; it still attaches to `ncaa-live-edge`. Agent instructions are in `/opt/AGENTS.md`; deployment helpers, Git repositories and secrets are under `/opt/deploy`, `/opt/git` and `/opt/secrets`.
- **Current images:** `ncaa-live-api:8a40531-ui2` (image ID `sha256:c3579f784dee52d74af8af4a9c7a71a1d95317ec929798db074abb2da40a01a2`) and `ncaa-live-worker:8a40531-ui2` (image ID `sha256:e67ea15599b6077f4a0a3e3e0c9bc187cb70454ca53b512236fdd56212ac15ba`). `/opt/sites/ncaa-live/.env` sets `LIVE_IMAGE_TAG=8a40531-ui2`. This tag includes the phone table fix.
- **Naming checks:** Preflight `servercheap-naming-check --compose -p ncaa-live -f /opt/sites/ncaa-live/compose.yaml -f /opt/sites/ncaa-live/compose.vps.yaml --env-file /opt/sites/ncaa-live/.env` passed. The full audit passed with 18 containers, 10 projects, 16 networks and 9 volumes. The hourly `servercheap-naming-check.timer` is active and its last run passed.
- **Cleanup and reboot:** The VPS rebooted on 2026-12-25; `/var/run/reboot-required` is gone. The old `official-cbb` directory and SQLite backup under `/home/dev`, the old `8a40531` image tags and release archives, and the old Traefik Compose backups were removed. HTTPS `/`, `/healthz` and `/readyz` returned 200 after the reboot.
- **Rollback:** The `official-cbb` stack and the `8a40531` images are no longer on the VPS, so the 2026-12-24 rollback steps are no longer available. To roll back the application, rebuild the chosen earlier commit, set `LIVE_IMAGE_TAG`, and reconcile the `ncaa-live` Compose project from `/opt/sites/ncaa-live`.

### 2026-12-25 — deploy visitor accounts, synced brackets and UI updates

- **Commit and images:** deployed local `main` commit `6adb2ec` (source archive SHA-256 `a9073bd1e8ed2856e61ff92a0ad6de5eccdd5cc1ab155201f80293564b36bf89`) to `/opt/sites/ncaa-live`. Built `ncaa-live-api:6adb2ec` (image ID `sha256:158668e8224845c8e1734c8e075527ca9771bb0011b5cd78fbaf6588f3ff1bb0`) and `ncaa-live-worker:6adb2ec` (image ID `sha256:a95d1dd9af57ae44f4290f4e10aad23a8e1fa7ac6f78e80508119099a2f31446`); `.env` sets `LIVE_IMAGE_TAG=6adb2ec`. No new environment variables were needed.
- **Preflight and deploy:** `servercheap-naming-check --compose -p ncaa-live -f /opt/sites/ncaa-live/compose.yaml -f /opt/sites/ncaa-live/compose.vps.yaml --env-file /opt/sites/ncaa-live/.env` passed before build. `docker compose -p ncaa-live -f compose.yaml -f compose.vps.yaml up -d --wait --wait-timeout 180` succeeded. The one-shot `ncaa-seed-v1` ran the additive schema migration (new `users` and `user_brackets` tables), exited 0, and the naming audit passed with 19 containers.
- **Live checks:** HTTPS `/`, `/healthz` and `/readyz` returned 200; health routes use `no-store`; unauthenticated `GetBoard` returned 401. Headless browser checks at 1440x900 and 390x844 covered the splash page, register, board (`Live`, `SYNCED`, 63/63 picks), News (40 cards), Model, Ops (operator form only), game `/game/201`, sign out and a fresh-browser sign-in that restored the 63-pick bracket from the account. No page-level horizontal overflow and no console errors. The temporary test accounts and their brackets were deleted afterwards.
- **Rollback:** set `LIVE_IMAGE_TAG=8a40531-ui2` in `.env` and run `docker compose -p ncaa-live -f compose.yaml -f compose.vps.yaml up -d --wait --wait-timeout 180`; the older images are still on the VPS. The new tables are additive and can stay when rolling back.
- **Known small copy issues:** the public splash still says "Your bracket saves in this browser." in one step, and the Ops sign-in form always says "Set `LIVE_OPERATOR_PASSWORD` on the server to enable this form." even when the variable is set. (Fixed in the next record.)

### 2026-12-25 — fix splash and Ops copy

- **Change:** splash step 2 now says the bracket saves to the account and syncs across devices. The session response has a new `operator_configured` field, and the Ops form shows the `LIVE_OPERATOR_PASSWORD` note only when that field is false.
- **Commit and images:** deployed local `main` commit `7582db4` (source archive SHA-256 `60fca8d7426a3fe682f7b80f2c3477d52cbf50ed89f8cee3f190eb433f6e1493`). Built `ncaa-live-api:7582db4` (image ID `sha256:13623a6a6562b3a293d2ca6e37597f814e04b7670468c524f9504b7cedbc6a16`) and `ncaa-live-worker:7582db4` (image ID `sha256:b9d419fd3ac346eba8f3ed5e19c4ee6b9375663ca062d11b536b58ee4d77ee17`); `.env` sets `LIVE_IMAGE_TAG=7582db4`. Naming preflight passed before build; `up -d --wait` succeeded; the seed exited 0; the naming audit passed with 19 containers.
- **Live checks:** `/healthz` and `/readyz` returned 200. `GetSession` returned `operatorConfigured: true`. Headless browser checks at 1440x900 and 390x844 found the new splash text, no old "saves in this browser" text, the Ops password form without the `LIVE_OPERATOR_PASSWORD` note, no page overflow and no console errors.
- **Rollback:** set `LIVE_IMAGE_TAG=6adb2ec` in `.env` and run `docker compose -p ncaa-live -f compose.yaml -f compose.vps.yaml up -d --wait --wait-timeout 180`. The previous images remain on the VPS.

### 2026-12-25 — remove old rollback images

- **Cleanup:** removed the older rollback images `ncaa-live-api:6adb2ec`, `ncaa-live-worker:6adb2ec`, `ncaa-live-api:8a40531-ui2` and `ncaa-live-worker:8a40531-ui2` from the VPS. Only `ncaa-live-api:7582db4` and `ncaa-live-worker:7582db4` remain, matching `LIVE_IMAGE_TAG=7582db4` in `/opt/sites/ncaa-live/.env`.
- **Checks:** `ncaa-api-v1` (healthy), `ncaa-worker-v1` and `ncaa-db-v1` (healthy) stay up; the naming audit passed with 19 containers. HTTPS `/`, `/healthz` and `/readyz` returned 200, and `GetSession` returned `operatorConfigured: true`.
- **Rollback:** the earlier `6adb2ec` and `8a40531-ui2` tags are gone. To roll back, rebuild the chosen earlier commit and set `LIVE_IMAGE_TAG` to its short SHA.

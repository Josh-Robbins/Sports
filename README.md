# NCAA Live

An event-driven NCAA bracket board. A Go server owns the schema, API, schedule,
account sessions and browser stream. A Python worker fetches sources, computes
projections and scores headline tone. React renders the front page, the board and
each visitor's bracket.

## Local development

Requires Go 1.26.7, Node 22, Python 3.13+ and uv. Generate the ignored protobuf
contracts before the first build:

```bash
sh scripts/generate.sh
# Windows PowerShell: ./scripts/generate.ps1

go run ./cmd/seed -demo -season 2026
npm --prefix frontend run build
go run ./cmd/server
# http://127.0.0.1:8080
```

The generation script installs pinned generators under `.tools/bin`, installs the
frontend with `npm ci`, and generates Go/TypeScript contracts. Docker performs
these steps inside its build and needs no host Go, Node, Python or Buf installation.

For frontend development, `npm --prefix frontend run dev` serves port 5173 and
proxies the API and stream to port 8080. SQLite is a development profile only.
To populate projections or fetch real data locally:

```bash
uv run --frozen --project worker python -m live_worker bracket-once
uv run --frozen --project worker python -m live_worker model-once
uv run --frozen --project worker python -m live_worker news-once
```

Restart the Go server after these commands to apply SQLite worker outputs.
Production Postgres applies outputs automatically through notifications.

## What a visitor can do

- **Front page and account** — `/` shows a public splash page that explains the board, the
  bracket, the probability lab, the model and the news feed. Visitors create an account at
  `/register` or sign in at `/login`. Accounts live in the same database as the rest of the
  app, with bcrypt password hashes and a signed 12-hour HttpOnly session cookie. The board,
  news, model, game pages and live stream require a session. The operator surface stays
  separate with its own password. Failed sign-in, registration and operator login attempts
  are limited in process memory: five failures in 15 minutes block that IP or account for
  five minutes.
- **Command center** — `/board` is one page for the board and the personal bracket. A hero
  card, a live or next-game spotlight, a region deck, a pickable bracket tree, a champion road
  and a probability lab. The old `/bracket` URL redirects here with its region search intact.
- **Your bracket** — pick every game in a 63-game bracket. Picks save to the account in the
  database (`user_brackets`) and follow the user across devices. This browser keeps a copy under
  `live.bracket.user.<userId>.<season>` as a fallback when the server is unreachable; operator
  sessions keep the bracket in the browser only. The first visit starts from the model's picks.
  A pick scores 1, 2, 4, 8, 16 or 32 points by round, but only if it was saved before tip-off.
  Past picks that missed the cutoff stay visible and say `Not scored`.
- **Probability test** — 10,000 local simulations with the same team strengths and model
  constants as the worker. It shows title probability, an expected score, a middle 80% range
  and the chance of a perfect saved path. This is a what-if, not betting.
- **News** — ESPN headlines with VADER tone from the headline and summary. The page calls it
  headline tone and averages it by team. It is not a fan poll or a locker-room report. News
  reads on open or Refresh and does not use the score SSE stream.

## Docker and VPS deployment

Copy `.env.example` to `.env` and configure separate database, session and operator
secrets. For a local Docker test:

```bash
docker compose -f compose.yaml -f compose.local.yaml up --build --wait
```

The VPS uses `compose.yaml` plus `compose.vps.yaml`, with Traefik/Cloudflare ingress,
no published host ports, an isolated Postgres network and worker egress. See
[the deployment runbook](docs/deployment.md) for staging, cutover from the existing
`official-cbb` stack, verification, backups and rollback. The default seed service
creates the schema and schedules only; sample bracket data requires `-demo` and is
rejected in production.

## Jobs and updates

- Go enqueues a durable job and its Postgres notification in one transaction.
- The worker claims with `FOR UPDATE SKIP LOCKED` and holds a session advisory lock
  until the job completes. Startup recovery requeues orphaned jobs.
- The idle worker waits for notifications. A queued retry supplies a deadline so
  retries run without waiting for another job; there is no heartbeat write.
- Worker output and `live_outputs` notification commit together. The API listens,
  applies payloads and publishes changed board snapshots. Startup/reconnect scans
  and a one-minute recovery scan cover interrupted output delivery.
- Source checks adapt to game activity. An unchanged payload produces no board
  change or SSE frame; ingest status and snapshot metadata can still be recorded.
- SSE comments every 60 seconds keep proxies from closing idle connections. News
  is separate and loads on open or Refresh, without score-stream events.

## Layout

| Path | Purpose |
|---|---|
| `cmd/` | API, schema/demo initializer and container healthcheck commands |
| `internal/` | Go API, Ent schema/generated code, store, scheduler and events |
| `proto/live/v1/` | Contracts generated into `gen/go/` and `frontend/src/gen/` |
| `frontend/` | React UI, routing, live client, unit and browser tests |
| `worker/` | Python ingestion/model worker and its locked dependencies |
| `scripts/` | Reproducible generation and isolated browser-test fixtures |
| `docs/` | Architecture, worker contract and deployment runbook |
| `docs/reference/` | Archived requirements and framework design notes |
| `.github/workflows/` | Unit, Postgres integration, browser and Docker checks |

The previous FastAPI app was removed from tracked source and remains in Git history.
Ignored local legacy data is preserved and excluded from builds.

## Validation

```bash
go test ./...
go vet ./...
uv run --frozen --project worker pytest
uv run --frozen --project worker ruff check worker scripts/seed-e2e.py
npm --prefix frontend run check
npm --prefix frontend test
cd frontend
npx playwright install chromium
npm run test:e2e
```

Browser tests launch their own server on port 18080 with a temporary SQLite database,
sample bracket, model output and deterministic news. They do not use the local app's
data or fetch external feeds. Build the frontend before running them.

Set `LIVE_TEST_DATABASE_URL` to a disposable Postgres database to enable integration
checks for transactional notifications, live output application, job locks and
retries. Tests create/drop isolated schemas. CI supplies Postgres and additionally
builds containers from a clean checkout and checks container startup/readiness.

## Generation

Rerun the generation script after editing protobuf contracts. For Ent schema edits:

```bash
go run entgo.io/ent/cmd/ent generate ./internal/ent/schema --target internal/ent
```

Ent code is committed; protobuf and router outputs are generated and ignored.
`internal/ent/tx_sql.go` is a maintained extension alongside generated Ent files.

## Known limits

- Run one API replica: the SSE hub and output apply path are process-local.
- SQLite has no Postgres notifications or advisory locks and is for development.
- NCAA adapters depend on upstream page/query shapes; source failures appear in
  `/ops`. Successful container health is not proof of successful source ingestion.
- Bracket sync writes the browser copy first and retries the server on the next edit or visit;
  it does not merge two devices that edited the same bracket at the same time. Accounts have no
  email verification or password reset flow yet.
- Metrics grade only predictions saved before tip-off. News tone is a word-list
  score of headlines and summaries, not a fan poll or a locker-room report.
- Source history has no automatic retention policy; monitor disk use and archive
  snapshots deliberately. Backup and restore procedures are in the runbook.

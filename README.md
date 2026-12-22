# NCAA Live

An event-driven NCAA bracket board. A Go server owns the schema, the API, the schedule and
the browser stream. A Python worker does the fetching, parsing, modeling and headline tone.
A visitor can build a device-local bracket, run probability tests, follow the score and read
the news. There is no heartbeat, no polling loop and no Python HTTP surface.

```
Browser ── Connect-RPC /rpc + SSE /live ──> Go server ──> Postgres
                                               ^             │
                                               │   jobs / notify
                                               │             v
                                            outbox <── Python worker
```

## Quick start (SQLite, no Docker)

```bash
# 1. Seed a season and the sample bracket
go run ./cmd/seed -season 2026

# 2. Build the UI once, then start the server
cd frontend && npm install && npm run build && cd ..
go run ./cmd/server
# http://127.0.0.1:8080
```

Run the bracket fetch, the model and the news once. The Go server applies pending worker
output on its next start with SQLite (there is no `LISTEN` on SQLite), so restart it after
these commands:

```bash
uv run --project worker python -m live_worker bracket-once
uv run --project worker python -m live_worker model-once
uv run --project worker python -m live_worker news-once
```

Or do all steps in one go, then reload the page:

```bash
uv run --project worker python -m live_worker bracket-once \
  && uv run --project worker python -m live_worker model-once \
  && uv run --project worker python -m live_worker news-once \
  && go run ./cmd/server
```

### Frontend dev server

```bash
cd frontend && npm run dev   # 127.0.0.1:5173, proxies /rpc and /live to :8080
```

## What a visitor can do

- **Command center** — one page for the board and the personal bracket. A hero card, a live or
  next-game spotlight, a region deck, a pickable bracket tree, a champion road and a
  probability lab.
  The old `/bracket` URL redirects here with its region search intact.
- **Your bracket** — pick every game in a 63-game bracket. It is stored in this browser under
  `live.bracket.<season>`; there is no visitor account. The first visit starts from the
  model's picks. A pick scores 1, 2, 4, 8, 16 or 32 points by round, but only if it was saved
  before tip-off. Past picks that missed the cutoff stay visible and say `Not scored`.
- **Probability test** — 10,000 local simulations with the same team strengths and model
  constants as the worker. It shows title probability, an expected score, a middle 80% range
  and the chance of a perfect saved path. This is a what-if, not betting.
- **News** — ESPN headlines with VADER tone from the headline and summary. The page calls it
  headline tone and averages it by team. It is not a fan poll or a locker-room report. News
  reads on open or Refresh and does not use the score SSE stream.

## Postgres and Docker

```bash
docker compose up --build
```

Three containers:

| Service | Port | Notes |
|---|---|---|
| `api` | 8080 | Serves the built frontend, Connect-RPC and SSE |
| `worker` | none | `LISTEN live_jobs`, advisory lock per job |
| `postgres` | 5432 (internal) | Data in the `pgdata` volume |

Set these before `docker compose up --build`:

```bash
export LIVE_SESSION_KEY="$(openssl rand -hex 32)"
export LIVE_OPERATOR_PASSWORD="choose-one"
```

The `seed` service runs once, seeds the season, exits, and the API starts after it. The compose
file runs the API with `LIVE_ENV=production`, so a `LIVE_SESSION_KEY` is required. Postgres
needs no extension.

## Jobs, schedule and no heartbeat

- A trigger is a `jobs` row plus `pg_notify('live_jobs')` in one transaction.
- The worker listens, claims with `FOR UPDATE SKIP LOCKED`, holds `pg_try_advisory_lock` for
  the whole job, and then blocks on `notifies()` until the next notification. There is no
  timer in the job loop.
- The worker writes its result and an outbox row in one transaction. Go applies worker output
  and publishes one board snapshot per real change.
- Go decides when a source is due: 20 s while a game is live, 2 min from two hours before
  tip-off, 10 min while the tournament is active, 6 h when idle, 24 h off-season. A refresh
  in `/ops` sets it to now.
- News is a separate source: 15 min while a game is live or tip-off is within 2 h, 1 h while
  the tournament is active, 6 h off-season. A news change does not bump the board revision and
  does not publish an SSE frame.
- A payload hash is kept in `source_snapshots`. An unchanged fetch writes nothing and
  publishes nothing. `If-None-Match` is used when the source returns an ETag.

SSE sends a `: keep-alive` comment every 60 s so a proxy does not close an idle stream. It is
not a trigger and it does no database work.

## Layout

| Path | What |
|---|---|
| `cmd/server`, `internal/` | Go API, Ent schema, hub, outbox, scheduler |
| `proto/live/v1` | Protobuf contract, generated into `gen/go` and `frontend/src/gen` |
| `worker/` | Python worker, no framework, `uv` managed |
| `frontend/` | React, TanStack Router and Query, one Live Client |
| `docs/` | Architecture, decisions, worker contract |
| `legacy/` | The previous FastAPI app, kept as reference |

## Tests

```bash
go test ./... && go vet ./...
cd worker && uv run pytest && uv run ruff check .
cd frontend && npm run test && npm run test:e2e && npm run typecheck
```

`npm run test:e2e` needs the server on `127.0.0.1:8080` with a seeded database.
Playwright installs its browser with `npx playwright install chromium`.

## Generation

```bash
buf generate                      # proto -> Go and TypeScript
go run entgo.io/ent/cmd/ent generate ./internal/ent/schema --target internal/ent
```

`frontend/src/gen` and `frontend/src/routeTree.gen.ts` are generated and ignored; run
`buf generate` after a clean clone before `npm run build`.

## Known limits

- SQLite is a development profile only. It has no `LISTEN/NOTIFY`, no `SKIP LOCKED` and no
  advisory locks, so the Go server applies pending worker output at startup and serves one
  writer at a time. Postgres is the production path.
- The source adapters target the public NCAA bracket page. If its persisted-query hash
  changes, the fetch fails loudly and `/ops` shows the error. There is no name-hash fallback.
- Metrics only count predictions stored before tip-off. A season with no pregame predictions
  shows "no graded games", not a number.
- A visitor bracket is device-local. Clearing browser storage removes it, and it does not sync
  to another device. Picks on games that already started are shown but not scored.
- News tone is a word-list score for a headline and summary. It is not a fan poll, and it
  cannot hear a coach, a player or a crowd.
- The ESPN news endpoint rejects the NCAA `Origin`/`Referer` pair and some non-browser clients;
  the worker sends normal ESPN web headers.

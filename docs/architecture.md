# Architecture

## Components

| Component | Responsibility | Does not |
|---|---|---|
| Go API (`cmd/server`) | Schema, Connect-RPC, SSE, auth, schedule, job enqueue, apply worker output, news read | Parse HTML, compute a projection |
| Go hub | Per-stream queues, replay window, revisions, outbox dispatch | Poll or send on a timer |
| Postgres | Domain tables, job queue, outbox, source schedule | Trigger work by itself |
| Python worker (`worker/`) | Fetch, parse, features, model, news sentiment, snapshot archive | Serve HTTP, write domain tables, schedule itself |
| React app | Read the board, own URL state, apply snapshots, keep a device-local bracket, run simulations | Poll on an interval |

## Data flow

1. Go's scheduler sleeps until the earliest `source_state.next_check_at`, then inserts a `jobs`
   row plus `pg_notify('live_jobs')` in one transaction. Operator refresh enqueues directly.
   The next due time is computed
   from the board state and stored.
2. The worker claims a job with `FOR UPDATE SKIP LOCKED`, holds a session advisory lock, fetches
   the source with conditional headers, and hashes the body.
3. If the hash equals the last snapshot, no domain output is written. Ingest status and
   snapshot metadata may still be recorded; the board does not change or publish a frame.
4. Otherwise the worker parses the page, writes `source_snapshots`, `ingest_runs` and a
   `model_outputs` row with a versioned JSON payload.
5. Go listens on `live_outputs`, scans durable pending outputs at startup/reconnect and once
   per minute for recovery, then applies the payload: it validates the shape, replaces the season's
   games (bracket) or predicts every game (model), upserts the teams and stats, and writes a
   `model_runs` row.
6. After commit Go evaluates final games, bumps the tournament revision and publishes one board
   snapshot. The snapshot is written to `outbox`, sent to the hub, and stamped `published_at`.
7. The browser's one EventSource receives `event: live` with the full board. TanStack Query's
   cache is replaced. No component fetches on a timer.

## News

`espn-news` is a third source in the same scheduler and claim path. The worker fetches the
public ESPN headline JSON, gives each headline-plus-summary a VADER score, and writes a `news`
`model_outputs` row. Go replaces the season's `news_items` rows in one transaction. The
public `GetNews` RPC returns the newest rows.

News has no SSE path and does not bump the board revision. The news page reads it when it
opens or when the visitor presses Refresh; a headline change is not a score change. News has
its own schedule: 15 min while a game is live or inside the two-hour tip-off window, 1 h while
the tournament is active, and 6 h off-season.

The score is headline tone. It is not a fan poll, a locker-room report or a claim about a
team. The page labels it that way.

## Local bracket

The bracket builder has no account and no server row. It lives in `localStorage` under
`live.bracket.<season>`, seeded once from the model's picks for that device. The browser
resolves each later game from the visitor's picks, using the bracket links returned by the
board. A pick saved before `startsAt` scores 1, 2, 4, 8, 16 or 32 points by round; a pick saved
after tip-off is shown but not scored. Changing an earlier winner clears picks that no longer
fit.

The board and the bracket share one route (`/`). The page owns the bracket state once, so the
hero card, region deck and bracket tree show the same picks. `/bracket` redirects to `/` and
keeps its `region` search. Connector lines follow the visitor's picks, not the official result,
so a missed pick ends that branch.

The probability test runs 10,000 local simulations. It uses the same team strengths and model
constants as the worker (`LOGIT_SCALE = 9.0`, `SEED_WEIGHT = 0.12`, clamp 0.03–0.97), so a
matchup the model never projected can still be priced. It is a what-if, not a betting pool.

## Why the outbox is inside the same process

`pg_notify` is delivered only after commit. The normal path does not need a relay: Go writes
the outbox row and publishes in-process right after commit, then stamps the row. The outbox
exists for the crash case, not the normal case. A sweep once a minute reads unpublished rows
(one indexed query, at most 50) and republishes them. That is recovery, not a heartbeat.

## Crash safety

A job is owned by a Postgres session, not a timestamp. The worker holds
`pg_try_advisory_lock(job_id)` on a dedicated connection for the whole run. If the process
dies, the connection dies and the lock is released. On startup every worker tries the lock on
`running` rows and requeues the ones with a free lock. Two workers cannot run the same job;
a stale `running` row cannot hide a live worker.

The browser gets a short-lived stream id from `OpenStream`. A valid attach or subscription
update gives the id a full window again. If the SSE connection drops, the client closes the
source, asks for a new stream id, opens a new EventSource and reads the board once, because
the new stream starts at the live tail. The server still replays from the ring when
`Last-Event-ID` is present, and sends an `invalidation` event when the id is outside the
window.

## Revision model

- `tournament.revision` bumps on every applied board change.
- `game.revision` bumps when a visible game field changes.
- An SSE snapshot carries the board revision. Identical revisions mean no visible change, so
  the apply path publishes nothing.
- Metrics (`model summary`) do not change the board, so they do not bump the revision.

## Scheduling

`source_state` holds `next_check_at`, `interval_seconds` and `reason`. The intervals:

| Condition | Interval |
|---|---|
| any game live | 20 s |
| tip-off within 2 h | 2 min |
| tournament active (a game today or tomorrow) | 10 min |
| tournament idle | 6 h |
| off-season (no future games, season over) | 24 h |
| operator refresh | now |

News uses a separate schedule: 15 min while a game is live or tip-off is within 2 h, 1 h while
the tournament is active, and 6 h off-season. A news change does not bump the board revision.

The scheduler recomputes intervals when it wakes, including after applied worker output.
The worker never changes the next due time.
Initial source checks are due immediately; changing an interval does not postpone overdue work.

## Auth

Public read on the board, model summary, game detail and news. Operator-only:
`TriggerIngest`, `TriggerModel` and every mutation. The operator logs in with the
`LIVE_OPERATOR_PASSWORD` value. A value that starts with `$2` is treated as a bcrypt hash;
anything else is compared in constant time. The session is a signed HMAC cookie
`live_session` valid for 12 hours, `HttpOnly`, `SameSite=Lax`, `Secure` in production.
Mutating RPCs also require `X-Live-Request: 1`, which a cross-site form cannot set.
`TriggerIngest` takes a `source` field: `ncaa-bracket`, `ncaa-stats`, `espn-news` or `all`. Any
other value is rejected with an invalid argument error. `TriggerIngest` also accepts `full` to
bypass the worker's fetch caches. `TriggerModel` has no such flag; a model run always reads the
current data and projects every game.

## Deployment

Three persistent containers (`api`, `worker`, `postgres`) and a one-shot schema initializer
(`seed`). Production publishes no host ports: Traefik reaches the API through a dedicated
edge network. The worker has no HTTP port; its resident LISTEN session identifies it as online
even while idle, and its per-job advisory lock protects recovery. Postgres stays internal.
See [deployment.md](deployment.md) for the maintained deployment and rollback procedure.

SQLite is the local profile. It cannot do `LISTEN/NOTIFY`, `SKIP LOCKED` or advisory locks, so
the Go server applies pending worker output at startup and `/ops` reads the database directly.
That difference is why the SQLite path is documented as dev-only.

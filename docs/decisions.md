# Decisions

Short records of the choices that shaped the rebuild. Each one names the alternative that
was rejected.

## 1. Rebuild on Live, keep Python as a worker

The old app was FastAPI + a static dashboard. The board now runs on Go + React with one Live
packet. Python keeps the fetch/parse/model code, but it has no HTTP surface: a job runner
subscribes to Postgres.

*Rejected:* adding a second service in front of FastAPI, or rewriting the model in Go. The
first keeps two writable paths to the data; the second throws away the tested logic.

## 2. No framework in the worker

The worker is a `LISTEN` + claim + advisory lock loop in about 300 lines. It uses psycopg 3,
pydantic 2, httpx, selectolax and structlog, nothing else.

*Rejected:* Celery, Dramatiq, RQ and arq need Redis or RabbitMQ. Temporal needs a server.
Prefect, Dagster and Airflow are a data platform for one job type. FastAPI and APScheduler
are the old app's shape and would add an HTTP surface and a timer.

## 3. Liveness is an advisory lock, not a timestamp

A worker holds `pg_try_advisory_lock(job_id)` for the whole job. The session dropping releases
it. A startup scan requeues `running` rows whose lock is free. There is no `heartbeat_at`
column and no reaper that guesses whether a worker is alive.

*Rejected:* a heartbeat column with a 30 s update. It writes constantly, and a paused process
can look alive while a dead one looks busy.

## 4. Outbox with in-process publish

The normal path publishes to the hub right after commit and stamps `published_at`. The outbox
is for the crash window: a sweep every minute republishes unpublished rows. One indexed query
per sweep, no business logic.

*Rejected:* publishing inside the transaction (a reader could see a row that later rolls back),
and a separate relay process (another moving part, and another idle loop).

## 5. SQLite is a dev profile (deviation)

There is no Docker on this machine, so local development runs on SQLite through modernc. It
has no `LISTEN/NOTIFY`, no `SKIP LOCKED` and no advisory locks. In that profile the worker
runs with `run-once`, and the Go server applies pending worker output at startup and when
`/ops` is read. Postgres remains the production path and the only place the crash-safe claim
protocol is exercised.

This is a documented deviation from "Postgres everywhere", not a second product mode.

## 6. Go writes `model_runs` (deviation)

The plan gave the worker four tables: `ingest_runs`, `model_runs`, `model_outputs`,
`source_snapshots`. In the build, the worker writes `ingest_runs`, `source_snapshots` and
`model_outputs`; Go writes `model_runs` when it applies a model payload.

Reason: the run row and the predictions it produced must be written together, and the
metrics are computed by Go from `predictions`. Splitting them would allow a run with no
predictions. `docs/worker-contract.md` records the final ownership.

## 7. Fixed model constants, walk-forward evaluation

The model is deliberately small: logit scale 9.0, seed weight 0.12, SOS weight 12.0, recent
form weight 1.2, clamp 0.03–0.97. Nothing is fitted on the season it grades.

*Rejected:* tuning weights on the same games used for the metrics. A walk-forward fit was
considered and is the next step if the constants stop being enough; the metric page already
stores per-prediction Brier and log loss so a future fit can be compared honestly.

## 8. The pregame prediction is immutable once a game starts

A prediction is kept if it was created before `starts_at` and the game is final. A later model
run updates the projection only for games that have not started. The model page grades only
those kept rows, so it never grades a call that was made after seeing the result.

*Rejected:* overwriting the row on every run (turns the metrics into a postgame exercise) and
deleting old runs (loses the audit trail).

## 9. SSE sends only real changes; the keep-alive is not a trigger

The hub publishes a full board snapshot when the revision changes. A `: keep-alive` comment
goes out every 60 s only to keep proxies from closing an idle stream; it does no database work
and it wakes no worker. The client has no `refetchInterval` and no `setInterval` polling.

*Rejected:* a 30 s heartbeat event or a timer-based refetch. Both make an idle board cost work.

## 10. npm for the frontend

The frontend uses npm. pnpm 11 blocks `esbuild`'s install script by default and fails the
install; approving builds needs an interactive command. npm runs the script and the old app
already used npm.

*Rejected:* pinning an older pnpm or committing a patched lockfile for a build-tool policy.

## 11. Bracket payloads replace the season

Applying a bracket payload deletes the season's games and predictions and recreates them from
the payload, then queues a model job. Later rounds arrive empty and the projection fills them
with `projected = true`. This keeps the source as the only authority for official results.

*Rejected:* per-game upserts. They leave stale games behind when the source changes its
bracket shape, and the revision would need a separate reconciliation pass.

## 12. Operator auth is a signed cookie plus a custom header

A public board needs no login. Refresh and model runs need an operator: password → signed
HMAC cookie (12 h, HttpOnly, SameSite=Lax, Secure in production). Mutating RPCs also require
`X-Live-Request: 1`, which a cross-site form cannot set.

*Rejected:* OAuth or a full identity provider for a one-operator tool, and a bearer token in
localStorage.

## 13. The visitor's bracket is device-local

The bracket builder has no account, no server table and no share link. It is a
`localStorage` value seeded once from the model's picks. The browser resolves later games from
the visitor's winners and scores only picks saved before tip-off.

*Rejected:* adding visitor accounts. The brief limits accounts to the operator, and a bracket
is not worth a sign-in, a password reset and a privacy policy. The cost is that a bracket does
not follow the visitor to another device; the page says so.

## 14. The board and the bracket are one command center

`/` is one page: a hero scorecard, a live/next-game spotlight, a region deck, the pickable
bracket tree, a champion road and a probability lab. The bracket state is owned once by the page,
so the card, the region deck and the tree cannot disagree. `/bracket` redirects to `/` and
preserves the `region` search.

*Rejected:* two routes that each load the board and own a copy of the bracket. The separation
was the reason the two pages felt like different products; a visitor had to change pages to
pick a game, then change back to see the score.

## 15. News sentiment is headline tone, not fan mood

The worker uses VADER on the ESPN headline and summary. The page calls it headline tone and
averages it by team over the current feed. A news change does not publish an SSE frame; the
page reads it on open or on Refresh.

*Rejected:* a social-media firehose and a fan-sentiment claim. The free Webz.io feed needs a
token, and a word-list score cannot hear a crowd, a coach or a locker room. Labeling it
honestly is better than inventing a mood index.

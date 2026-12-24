# Worker contract (v1)

The Python worker is a job runner. It has no HTTP surface, no framework and no in-memory
state that matters. Go owns the schema, the schedule and every write to the tables the board
reads. The worker reads domain tables and writes only its own tables.

This document is the agreement between both sides. If you change a payload, bump
`schema_version`, update `worker/src/live_worker/contract.py`, the Go structs in
`internal/store/materialize.go` and `docs/decisions.md`.

## Ownership

| Table | Owner | Notes |
|---|---|---|
| `tournaments`, `regions`, `teams`, `team_stats`, `games`, `predictions` | Go | Ent migrations create them. The board only reads these. |
| `jobs` | Go inserts; worker updates status | `pg_notify('live_jobs')` is sent in the same transaction as the insert. |
| `outbox` | Go | Go inserts, publishes and marks `published_at` after applying worker outputs. |
| `ingest_runs`, `source_snapshots`, `model_outputs` | worker | Go reads them for `/ops`. A `model_outputs` row is applied once and then stamped `applied_at`. |
| `model_runs` | Go | Written when a `model` payload is applied, because the run and its predictions must agree. |
| `news_items` | Go | Replaced from a `news` payload. The public board reads it through `GetNews`; the worker never writes it. |
| `source_states` | Go schedules; worker records check outcome | ETags come from `source_snapshots`; there is no `ops_state` table. |

`model_runs` is the one deviation from the original four-table list: Go writes it, not the
worker. Metrics and evaluation are Go bookkeeping and already read `predictions`.

## Job kinds

| `kind` | Payload | What the worker does |
|---|---|---|
| `ingest` | `{"source": "ncaa-bracket" \| "ncaa-stats" \| "espn-news" \| "all", "full": false}` | Fetch the named source, parse it, write a `source_snapshots` row and a `model_outputs` row with the parsed payload. Go applies it. `all` runs all three sources in one job. |
| `model` | `{"season": 2026}` | Read `games` and `team_stats`, project every game, write a `model_outputs` row with the result. |

`ingest` accepts `full: true` and it forces a fresh pass. The worker sends no `If-None-Match` and
skips the checksum shortcut, so the source is fetched, parsed and written again even when it has
not changed. With `all`, each source runs in turn; a failure in one does not stop the others,
and the job fails after the list. The `model` job has no `full` flag: the worker keeps no cache
and already projects every game on each run.

Both kinds only insert a `model_outputs` row. The worker never writes a domain table, and it
never queues the next job. The outbox/notify path is Go's job after apply.

A job row has `id`, `kind`, `payload_json`, `status` (`queued` / `running` / `done` / `failed`),
`attempts`, `run_after`, `error`, `created_at`, `started_at`, `finished_at`.

## Claim protocol

1. `LISTEN live_jobs` on one autocommit connection. Listen before the first claim so no
   notification is missed.
2. Claim one row:

   ```sql
   SELECT id, kind, payload_json, attempts
   FROM jobs
   WHERE status = 'queued' AND run_after <= now()
   ORDER BY id
   FOR UPDATE SKIP LOCKED
   LIMIT 1;
   ```

3. Take `pg_try_advisory_lock($job_id)` on the claim connection before committing the
   `UPDATE ... SET status = 'running', started_at = now(), attempts = attempts + 1`.
   Keep this session pinned. If the lock is not free, leave the row alone.
4. Run the job after committing the claim. Output and its `live_outputs` notification
   share a transaction. Snapshot metadata is recorded after the durable output so a
   failed output write cannot make the retry skip that payload.
5. Release the advisory lock and close the pinned connection.
6. Wait for a notification or the earliest queued retry deadline. With no queued retry,
   wait indefinitely. There is no heartbeat write or fixed polling interval.

On startup a worker looks for `status = 'running'` rows, tries the advisory lock, and requeues
any whose lock is free. With SQLite there is no advisory lock, so `run-once` does a single
direct pass and the Go server applies pending outputs at startup.

## Retries

`attempts` increments on every claim. On failure:

```
run_after = now() + min(2^(attempts - 1) * 30s, 15min)
```

After 5 attempts the row becomes `failed` and the error is stored (truncated to 1000 chars).
A job error never stops the loop.

## Payloads

All payloads are JSON with `"schema_version": 1`, a `"kind"` discriminator and a `"season"`.
Games are flat records; there is no nested team object.

### `kind: "bracket"`

```json
{
  "schema_version": 1,
  "kind": "bracket",
  "season": 2026,
  "ncaa_season_year": 2026,
  "title": "NCAA Division I Men's Basketball Championship",
  "generated_at": "2026-03-20T12:00:00Z",
  "games": [
    {
      "bracket_id": 1,
      "next_bracket_id": 9,
      "slot_in_next": 1,
      "round_number": 1,
      "round_label": "Round of 64",
      "region": "East",
      "status": "final",
      "state_label": "Final",
      "starts_at": "2026-03-20T16:00:00Z",
      "venue": "Pittsburgh, PA",
      "team_a_team_id": 1,
      "team_a_name": "Duke",
      "team_a_seed": 1,
      "team_a_score": 78,
      "team_b_team_id": 16,
      "team_b_name": "Seton Hall",
      "team_b_seed": 16,
      "team_b_score": 72,
      "official_winner_team_id": 1,
      "state_is_official": true
    }
  ]
}
```

`status` is one of `scheduled`, `live`, `final`, `canceled`, `postponed`.
`state_is_official` says whether `state_label` comes from the source (`true`) or was derived
by the worker (`false`). The board never shows a derived label as official.

Go applies a bracket payload inside one transaction: it deletes the season's games and
predictions, recreates every game from the payload, upserts team names, bumps the tournament
revision, publishes the board and queues a `model` job. Later rounds arrive with empty team
names and are filled again by the projection.

### `kind: "stats"`

```json
{
  "schema_version": 1,
  "kind": "stats",
  "season": 2026,
  "model_version": "",
  "generated_at": "2026-03-20T12:00:00Z",
  "team_stats": [
    {"team_name": "Duke", "as_of": "2026-03-19", "values": {"adj_em": 28.4, "sos": 9.1, "recent_form": "8-2"}}
  ]
}
```

Units, fixed by this contract:

| Key | Unit | Range |
|---|---|---|
| `adj_em` | points per 100 possessions | roughly -30 to +35 |
| `sos` | points per 100 possessions | roughly -10 to +15 |
| `recent_form` | `"W-L"` over the last ten games | `"10-0"` to `"0-10"` |

`adj_em` is a rating, not a margin, and not a percentage. The old app mixed those units; the
worker keeps the unit in the key name and converts once in the model.

### `kind: "model"`

```json
{
  "schema_version": 1,
  "kind": "model",
  "season": 2026,
  "model_version": "2026.03.20-1",
  "generated_at": "2026-03-20T12:00:00Z",
  "games": [
    {
      "bracket_id": 1,
      "team_a_team_id": 1,
      "team_a_name": "Duke",
      "team_a_seed": 1,
      "team_b_team_id": 16,
      "team_b_name": "Seton Hall",
      "team_b_seed": 16,
      "winner_team_id": 1,
      "winner_name": "Duke",
      "win_probability": 0.87,
      "factors": ["Efficiency margin +14.2", "Seed edge +9", "Recent form 8-2"],
      "summary": "Duke projects ahead of Seton Hall (87%) on efficiency margin and seed position.",
      "projected": false
    }
  ],
  "team_stats": []
}
```

`projected` is `true` when the game's participants come from the model rather than the source.
The worker skips a game whose teams are not both set.

Validation in `Store.ApplyOutput` (the Go application service):

- `schema_version` must be 1 and `season` must be positive, or the whole payload is rejected.
- A game needs a `bracket_id` and a non-empty `winner_name`.
- `win_probability` must be in `[0, 1]`. A value outside rejects the payload; it is not clamped.
- An unknown `bracket_id` is skipped.
- A rejected payload is stamped `applied_at` anyway. Bad data is not retried in a loop.

Applying a model payload, in one transaction:

1. Create a `model_runs` row with the version, prediction count and outcome.
2. For each game, keep the existing prediction when the game is `final` and a row was created
   before its `starts_at`. That pregame row is the only honest input for the metrics. Otherwise
   replace the newest row.
3. Update the game's prediction fields. When `projected` is true, also fill both team slots and
   set `projected = true`.
4. Bump the game row's revision when a visible value changed.
5. After commit, evaluate every final game that has an official winner, bump the tournament
   revision, and publish one board snapshot through the hub and outbox.

### `kind: "news"`

```json
{
  "schema_version": 1,
  "kind": "news",
  "season": 2026,
  "model_version": "espn-news",
  "generated_at": "2026-03-20T12:00:00Z",
  "items": [
    {
      "id": "espn-12345",
      "headline": "Duke holds off a late run to reach the Sweet 16",
      "summary": "Duke led by 12 and survived a late push.",
      "url": "https://www.espn.com/mens-college-basketball/story/_/id/12345",
      "source": "espn",
      "published_at": "2026-03-20T10:30:00Z",
      "teams": ["Duke"],
      "sentiment": 0.42,
      "sentiment_label": "positive"
    }
  ]
}
```

`items` is a snapshot, not an incremental feed. Go deletes the season's `news_items` rows and
inserts the payload in one transaction. Every item needs an `id` and a `headline`; sentiment
must be in `[-1, 1]`. More than 100 items are truncated, and duplicate IDs reject the payload.

`sentiment` is VADER's compound score for the headline plus summary. It measures headline
tone, not fan mood, a poll or a claim about a team. `teams` are names from the season's
`teams` table found in the categories or text. An empty or unchanged fetch writes nothing.

Applying news does not bump the tournament revision and does not publish an SSE frame. The
news page reads `GetNews` when it opens or when the operator presses Refresh.

## Outbox

| Column | Meaning |
|---|---|
| `event_id` | SSE event id, used for `Last-Event-ID` replay |
| `resource_type` / `resource_id` | `board` / season |
| `revision` | Board revision at publish time |
| `payload_json` | Full board snapshot |
| `published_at` | Null until the dispatcher publishes it |
| `attempts` | Incremented by the recovery sweep |

The normal path publishes in-process right after commit and stamps `published_at` at once. A
recovery sweep runs once a minute and republishes rows left behind by a crash: one indexed
`SELECT ... WHERE published_at IS NULL`, at most 50 rows per pass, max 5 attempts.

## Non-goals

- The worker does not touch `games`, `tournaments`, `predictions` or `news_items`.
- The worker does not schedule itself. `source_state.next_check_at` is computed by Go.
- The worker does not hold a database transaction while fetching from the network.
- The worker does not retry a fetch inside a job; the job retry covers it.
- The worker has no API and no metrics endpoint.

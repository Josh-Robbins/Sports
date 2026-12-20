# Live Product Brief

This file contains product-specific facts for a project built with Live.

Use it together with `dev.md`, `setup.md`, and `questions.md`. Treat this file as requirements input, not as the full development prompt.

Live is the approved framework architecture unless the user explicitly changes it: a Go and React full-stack application platform with Vite, TanStack Router, TanStack Query, a centralized Live Client, typed Connect-RPC reads and commands, Protobuf contracts, Ent persistence, Goth/Gothic OAuth, Gorilla Sessions, optional SSE synchronization, optional Melody WebSockets, and optional Wails desktop support.

## Product Facts

- **Product name:** Live Sports Board (NCAA bracket edition)
- **Product type:** public web dashboard with an operator console
- **Target users:** college basketball fans who want the real bracket and the model's read on it; one operator who keeps the data fresh
- **Primary problem:** bracket sites show scores but not a transparent, self-scoring projection, and the data pipeline is invisible when it breaks
- **Primary user outcome:** see the official bracket, the projected winner for every game, and how the model has scored itself, on one page that updates in place
- **Primary business outcome:** a dependable public board that needs no manual refresh and no manual repair
- **MVP success criteria:** the board loads from the database, a finished game updates through SSE without a page reload, the model page reports accuracy, Brier score and log loss per round, and the operator can trigger a sync and see the job state
- **Non-goals and deferred work:** no betting or odds, no user accounts beyond the operator, no injury claims, no mobile app, no Wails desktop build, no multi-season archive browser

## Users, Roles, And Permissions

- **User roles:** anonymous visitor (read), operator (read plus trigger ingest and model runs)
- **Tenant or workspace model:** none; one public board per deployment
- **Permission boundaries:** anonymous users may read the board, a game, the model summary and the public half of the ops state. Only the operator session may trigger ingest or model runs.
- **Public access:** anonymous read, operator login with a password from the environment
- **Audit or history requirements:** every job, ingest run, model run and snapshot is kept with timestamps and outcome

## Core Workflows

- **Primary workflow 1:** a visitor opens the board, scans a region, and opens one game to read the projection and the reasons
- **Primary workflow 2:** a source changes; the worker ingests it, the model recomputes, the server materializes, and every open board updates through SSE
- **Primary workflow 3:** the operator sees a stale source, presses refresh, and watches the job move from queued to done
- **Critical edge cases:** source unchanged, source down, parser returns an unexpected shape, worker dies mid-job, client offline, no tournament data loaded
- **Success states:** board current, model metrics visible, job done
- **Validation failure states:** the payload fails the schema check; the job fails with a readable error and the board keeps its last good state
- **Permission failure states:** an anonymous user tries a command; the server returns permission denied and the UI hides the control

## Screens And Information Architecture

- **Required pages or screens:** board (`/`), game detail (`/game/{bracketId}`), model (`/model`), ops (`/ops`)
- **Navigation model:** TanStack Router; the board owns `region` and `round` search params so a filtered view is shareable; the game route owns the bracket id
- **Authenticated app areas:** the operator controls inside `/ops` and `/model`
- **Public site areas:** all read screens
- **Admin or owner areas:** `/ops`
- **Empty, loading, error, offline, and permission-denied states that matter:** no tournament loaded, stream disconnected, board stale, login failed, job failed

## Data Model

- **Main records and entities:** tournament, region, game, game team slot, team, team stat snapshot, prediction, model run, source snapshot, ingest run, job, outbox event
- **Important relationships:** a tournament has regions and games; a game has two team slots; a prediction belongs to a game and a model run
- **Ownership rules:** public; written only by the server and its worker
- **Revision or version needs:** the board carries a revision; games carry a revision; events carry an event id and a revision
- **Soft deletion or recovery needs:** no soft delete; the outbox keeps undelivered events until published
- **Search, filtering, sorting, or pagination needs:** filter by region and round; one season at a time
- **File, image, or attachment needs:** raw source snapshots on disk, checksum addressed
- **Data retention or export needs:** keep one season plus the last 90 days of runs and snapshots

## Realtime Requirements

- **Request-driven only:** ops tables, model tables, snapshot lists
- **Synchronized:** the board, its games and the model summary
- **Collaborative:** none
- **Desktop local events:** none
- **Resources that should stay synchronized:** board state and model metrics
- **Notifications or background progress:** job state in `/ops`
- **Optimistic UI needs:** none; all commands are operator actions with a visible job
- **Replay, snapshot, or conflict expectations:** bounded in-memory replay of recent events, then a fresh snapshot read

## Authentication And Account Model

- **Authentication mode:** one operator password from the environment, signed session cookie
- **OAuth/session model:** optional Goth provider can be added later; the Live application session is a signed cookie
- **Registration flow:** none
- **Session duration and revocation needs:** 12 hours, rotation on login, logout clears the cookie
- **User profile fields:** none
- **Sensitive actions requiring confirmation or reauthentication:** ingest and model triggers show a job result

## Integrations

- **External APIs:** NCAA bracket and team-stat feeds, ESPN public scoreboard
- **Email or messaging:** none
- **Payments or billing:** none
- **Calendar, files, storage, or documents:** local snapshot directory, checksum addressed
- **Analytics, observability, or admin tools:** structured JSON logs
- **Import/export formats:** JSON worker payloads with a schema version
- **Secrets or environment variables expected:** `LIVE_DATABASE_URL`, `LIVE_OPERATOR_PASSWORD`, `LIVE_SESSION_KEY`, `LIVE_SNAPSHOT_DIR`

## Platform And Deployment

- **Repository name:** sports
- **Go module path and import prefix:** `github.com/covalentdesigns/ncaa-live`
- **Web target:** public web
- **Desktop target:** none
- **Database target:** PostgreSQL in production, SQLite for local development
- **Docker/Linux needs:** `api`, `worker`, `postgres` compose stack
- **Hosting target:** the existing VPS behind Traefik
- **Fixed development ports, if different from defaults:** frontend `5173`, backend `8080`, postgres `5432`
- **CI, Git host, release, or versioning expectations:** manual checks for now; semantic versioning later

## Visual Direction

- **Brand personality:** precise, calm, sports-desk utility
- **Visual references:** a printed tournament bracket, a broadcast score bug
- **Approved component library, if any:** none; plain React with a small design system
- **Color preferences:** deep navy field, warm paper cards, one red accent
- **Typography preferences:** a strong condensed display face for numbers, system sans for text
- **Density:** compact operational UI
- **Responsive priority:** desktop first, readable on mobile
- **Accessibility requirement:** WCAG 2.2 AA
- **Assets available:** none

## Planning Gate

Planning is complete and approved for the rebuild. See `docs/decisions.md` and the approved plan in the project conversation.

# Cleanup verification — 2026-12-24

## Scope

- Removed 58 tracked files belonging to the old FastAPI application. Git history
  retains them; ignored local databases, screenshots and other legacy data remain.
- Moved eight requirements/framework documents into `docs/reference/`.
- Preserved every current frontend UI source file. The pre-existing modified
  `frontend/src/styles.css` was left byte-for-byte intact; its SHA-256 before and
  after cleanup is `06C6ABBB07FD7D4E517D1B686201DCAF6AD7855687F171CA6C7921E166319FCD`.
- Removed unused imports, placeholder references, an unused worker sleep helper
  and unused snapshot configuration on the API.

## Runtime and deployment corrections

The running API now consumes Postgres worker notifications and wakes the scheduler
after applying output. Job enqueue and notification share a transaction. Worker
claims retain advisory locks through completion, recovery uses one lock-owning
session, and retry deadlines wake the worker without another incoming job. Snapshot
booleans use the correct Postgres type; failed output writes no longer cache a
payload as successfully ingested. Worker presence includes its idle LISTEN session.

Docker builds generate protobuf output from a clean checkout. Production gets
readiness checks, non-root API/worker processes, persistent snapshots, rotating
logs, required secrets, isolated networking and a Traefik overlay. Sample games
require an explicit development-only flag. API logs no longer print database
credentials. Hashed frontend assets receive immutable caching and missing assets
return 404; application HTML revalidates.

## Checks performed

| Check | Result |
|---|---|
| Go tests | Passed; the Postgres-only test skipped without a test database |
| `go vet ./...` | Passed |
| Linux amd64 builds | API, seed and healthcheck built successfully with CGO disabled |
| Python tests | 21 passed, 2 Postgres-only tests skipped |
| Ruff | Passed for worker and browser-test fixture |
| Protobuf generation | Completed with installed pinned generators |
| Frontend production build | Passed using a temporary sandbox configuration |
| TypeScript | Passed |
| Frontend unit tests | 10 passed |
| Browser assertions | All 6 passed against an isolated seeded database |
| Compose/workflow YAML syntax | Parsed successfully |
| Git whitespace check | Passed |

Windows sandbox path resolution returned EPERM in Vite. Build/unit validation
used a temporary copy with `resolve.preserveSymlinks=true`; this workaround was not
added to project configuration. Browser testing used the installed Chromium path.
All browser tests reported success, but Windows sandbox process teardown stalled
and the harness was interrupted afterward. The test database was isolated from
the user's existing data.

## Remaining release gate

Docker is unavailable locally and the VPS SSH connection was denied by this
environment. Docker builds/startup, actual Postgres integration and live VPS routing
therefore remain unverified. The CI workflow now runs these integration/container
checks, but was not pushed or executed remotely during this task. YAML parsing and
Linux cross-compilation do not substitute for those checks.

Run that workflow successfully before production cutover, then follow
`docs/deployment.md` to verify the existing stack, back up its data, stage the new
release and switch the route. No production deployment, remote configuration
change, commit or push was performed.

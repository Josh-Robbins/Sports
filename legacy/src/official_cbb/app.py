from __future__ import annotations

import asyncio
import hashlib
import json
import threading
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Callable

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    RedirectResponse,
    StreamingResponse,
)
from fastapi.staticfiles import StaticFiles

from .api_models import (
    BracketEvaluationResponse,
    ClientStateResponse,
    DataCheckpointCreateRequest,
    DataCheckpointDetailResponse,
    DataCheckpointEntryResponse,
    DataCheckpointResponse,
    FetchSnapshotRequest,
    FetchSnapshotResponse,
    HealthResponse,
    ModelActivityMonitorResponse,
    ModelActivityResponse,
    ModelActivityRunResponse,
    ParsedSummaryResponse,
    SimulationSettingsResponse,
    SnapshotResponse,
    SourceCoverageReadinessResponse,
    SourceCoverageTeamReadinessResponse,
    SourceResponse,
    SourceWatchCreateRequest,
    SourceWatchResponse,
    SourceWatchRunRequest,
    SourceWatchRunResponse,
    SourceWatchSeedRequest,
    StreamHealthIssueResponse,
    StreamHealthResponse,
    StreamRefreshRequest,
    StreamRefreshResponse,
    TeamCreateRequest,
    TeamResponse,
    TeamStatSnapshotResponse,
    TournamentBracketResponse,
    TournamentGameResponse,
    TournamentGameTeamResponse,
    TournamentRefreshSummaryResponse,
    TournamentSummaryResponse,
    TournamentSyncRequest,
    TournamentSyncResponse,
)
from .http_client import OfficialHTTPClient
from .services import (
    NCAATournamentIngestionService,
    SnapshotIngestionService,
    SourceCoverageReadinessService,
    TeamContextService,
)
from .settings import AppSettings, get_settings
from .store import OfficialCBBStore
from .tournament import TournamentService
from .watching import SourceWatchService

REVISION_CACHE_TTL_SECONDS = 2.0


def get_store(request: Request) -> OfficialCBBStore:
    return request.app.state.store


def get_snapshot_service(request: Request) -> SnapshotIngestionService:
    return SnapshotIngestionService(
        store=request.app.state.store,
        http_client=request.app.state.http_client,
    )


def get_tournament_ingestion_service(request: Request) -> NCAATournamentIngestionService:
    return NCAATournamentIngestionService(
        store=request.app.state.store,
        http_client=request.app.state.http_client,
    )


def get_watch_service(request: Request) -> SourceWatchService:
    return SourceWatchService(
        store=request.app.state.store,
        http_client=request.app.state.http_client,
    )


StoreDep = Annotated[OfficialCBBStore, Depends(get_store)]
SnapshotServiceDep = Annotated[SnapshotIngestionService, Depends(get_snapshot_service)]
TournamentIngestionServiceDep = Annotated[
    NCAATournamentIngestionService,
    Depends(get_tournament_ingestion_service),
]
WatchServiceDep = Annotated[SourceWatchService, Depends(get_watch_service)]


def _revision_from_files(files: list[Path]) -> str | None:
    existing = [path for path in files if path.is_file()]
    if not existing:
        return None

    digest = hashlib.sha256()
    for path in sorted(existing):
        stat = path.stat()
        digest.update(str(path).encode("utf-8"))
        digest.update(str(stat.st_mtime_ns).encode("utf-8"))
        digest.update(str(stat.st_size).encode("utf-8"))
    return digest.hexdigest()[:16]


def _backend_source_revision() -> str:
    backend_root = Path(__file__).parent
    return _revision_from_files(list(backend_root.rglob("*.py"))) or "unavailable"


def _frontend_revision(static_dir: Path) -> str | None:
    dashboard_app_dir = static_dir / "dashboard-app"
    files = list(dashboard_app_dir.rglob("*"))
    fallback_dashboard = static_dir / "dashboard.html"
    if fallback_dashboard.is_file():
        files.append(fallback_dashboard)
    return _revision_from_files(files)


def _cached_revision(
    app: FastAPI,
    cache_key: str,
    resolver: Callable[[], str | None],
) -> str | None:
    now = time.monotonic()
    cached = app.state.revision_cache.get(cache_key)
    if cached is not None and (now - cached["checked_at"]) < REVISION_CACHE_TTL_SECONDS:
        return cached["value"]

    value = resolver()
    app.state.revision_cache[cache_key] = {
        "checked_at": now,
        "value": value,
    }
    return value


def _live_update_state(
    store: OfficialCBBStore,
    watch_service: SourceWatchService,
    season: int | None,
) -> dict[str, str | int | None]:
    board_state = store.get_board_state_snapshot(season)
    stream_summary = watch_service.get_stream_health()
    latest_watch_run = store.list_source_watch_runs(limit=1)
    latest_checkpoint = store.list_data_checkpoints(limit=1)
    payload: dict[str, str | int | None] = {
        "season": board_state["season"] if board_state is not None else season,
        "board_revision": (
            str(board_state["board_revision"])
            if board_state is not None and board_state.get("board_revision") is not None
            else None
        ),
        "stream_status": stream_summary.status,
        "healthy_watch_count": stream_summary.healthy_watch_count,
        "overdue_watch_count": stream_summary.overdue_watch_count,
        "error_watch_count": stream_summary.error_watch_count,
        "latest_watch_run_id": (
            int(latest_watch_run[0]["id"]) if latest_watch_run else None
        ),
        "latest_checkpoint_id": (
            int(latest_checkpoint[0]["id"]) if latest_checkpoint else None
        ),
    }
    payload_json = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    payload["revision"] = hashlib.sha256(payload_json.encode("utf-8")).hexdigest()[:16]
    return payload


def _backfill_team_context_for_existing_data(store: OfficialCBBStore) -> None:
    team_context_service = TeamContextService(store)
    for tournament in store.list_tournaments():
        season = int(tournament["season"])
        team_ids = {
            int(row["team_id"])
            for row in store.list_team_stat_snapshots(season, limit=500)
        }
        if not team_ids:
            continue

        lineup_context_team_ids = {
            int(row["entity_id"])
            for row in store.list_latest_derived_feature_snapshots(
                season,
                TeamContextService.LINEUP_FEATURE_SET,
                entity_type="team",
            )
        }
        if team_ids.issubset(lineup_context_team_ids):
            continue

        team_context_service.refresh_for_season(season)


def create_app(settings: AppSettings | None = None) -> FastAPI:
    resolved_settings = settings or get_settings()
    static_dir = Path(__file__).parent / "static"
    dashboard_app_dir = static_dir / "dashboard-app"

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        store = OfficialCBBStore(
            db_path=resolved_settings.db_path,
            snapshots_dir=resolved_settings.snapshots_dir,
        )
        store.initialize()
        store.seed_default_sources()
        _backfill_team_context_for_existing_data(store)
        http_client = OfficialHTTPClient(resolved_settings)

        app.state.settings = resolved_settings
        app.state.store = store
        app.state.http_client = http_client
        refresh_lock = threading.Lock()
        app.state.refresh_lock = refresh_lock
        app.state.revision_cache = {}
        app.state.backend_loaded_revision = _backend_source_revision()
        scheduler = None
        
        def run_scheduled_watch_poll() -> None:
            if not refresh_lock.acquire(blocking=False):
                return
            try:
                watch_service = SourceWatchService(store, http_client)
                results = watch_service.run_due_watches(
                    limit=resolved_settings.watch_scheduler_batch_size
                )
                watch_service.sync_tournaments_for_results(results)
            finally:
                refresh_lock.release()

        if resolved_settings.watch_scheduler_enabled:
            scheduler = BackgroundScheduler(timezone="UTC")
            scheduler.add_job(
                run_scheduled_watch_poll,
                "interval",
                seconds=resolved_settings.watch_scheduler_interval_seconds,
                id="source-watch-poller",
                replace_existing=True,
                max_instances=1,
                coalesce=True,
            )
            scheduler.start()
        app.state.scheduler = scheduler
        try:
            yield
        finally:
            if scheduler is not None:
                scheduler.shutdown(wait=False)
            http_client.close()

    app = FastAPI(
        title=resolved_settings.app_name,
        version="0.2.0",
        summary="NCAA plus ESPN data store, bracket API, and simulation dashboard.",
        description=(
            "A small service for storing NCAA and ESPN source documents, exposing "
            "structured data, and powering a bracket simulation dashboard."
        ),
        openapi_tags=[
            {"name": "system", "description": "Health and service metadata."},
            {"name": "stream", "description": "Watch stream health and checkpoints."},
            {"name": "sources", "description": "Authoritative source registry."},
            {"name": "snapshots", "description": "Raw official document snapshots."},
            {"name": "teams", "description": "Team records and metadata."},
            {"name": "tournaments", "description": "Structured NCAA tournament data."},
            {"name": "watches", "description": "Tracked official-source watch streams."},
            {"name": "bracket", "description": "Bracket projections and simulation output."},
            {"name": "dashboard", "description": "Interactive HTML dashboard."},
        ],
        lifespan=lifespan,
    )
    app.mount("/static", StaticFiles(directory=static_dir), name="static")

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request_id = uuid.uuid4().hex
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        is_dashboard_ui = (
            request.url.path == "/dashboard"
            or request.url.path.startswith("/dashboard/")
            or request.url.path.startswith("/static/dashboard-app")
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        response.headers["Cache-Control"] = "no-store"
        if is_dashboard_ui:
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; "
                "script-src 'self' 'unsafe-inline'; "
                "style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data:; "
                "connect-src 'self'; "
                "frame-ancestors 'none'; "
                "base-uri 'self'; "
                "object-src 'none'"
            )
        else:
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; "
                "script-src 'self'; "
                "style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data:; "
                "connect-src 'self'; "
                "frame-ancestors 'none'; "
                "base-uri 'self'; "
                "object-src 'none'"
            )
        if request.url.scheme == "https":
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response

    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException):
        request_id = getattr(request.state, "request_id", None)
        detail = exc.detail if isinstance(exc.detail, str) else "Request failed."
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "detail": detail,
                "request_id": request_id,
            },
            headers={"X-Request-ID": request_id} if request_id else None,
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        request_id = getattr(request.state, "request_id", None)
        return JSONResponse(
            status_code=500,
            content={
                "detail": "The server could not complete the request.",
                "request_id": request_id,
            },
            headers={"X-Request-ID": request_id} if request_id else None,
        )

    def system_health(store: StoreDep) -> HealthResponse:
        return HealthResponse(
            status="ok",
            app_env=resolved_settings.app_env,
            db_path=resolved_settings.db_path,
            snapshots_dir=resolved_settings.snapshots_dir,
            source_count=store.count_sources(),
            snapshot_count=store.count_snapshots(),
            team_count=store.count_teams(),
            tournament_count=store.count_tournaments(),
            watch_count=store.count_source_watches(),
        )

    @app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
    def root() -> RedirectResponse:
        return RedirectResponse(url="/dashboard", status_code=307)

    @app.get("/healthz", response_model=HealthResponse, tags=["system"])
    def healthz(store: StoreDep) -> HealthResponse:
        return system_health(store)

    @app.get("/client-state", response_model=ClientStateResponse, tags=["system"])
    def client_state(
        request: Request,
        store: StoreDep,
        season: int | None = Query(default=None, ge=2000, le=2100),
    ) -> ClientStateResponse:
        board_state = store.get_board_state_snapshot(season)
        backend_loaded_revision = request.app.state.backend_loaded_revision
        backend_source_revision = _cached_revision(
            request.app,
            "backend_source_revision",
            _backend_source_revision,
        )
        frontend_revision = _cached_revision(
            request.app,
            "frontend_revision",
            lambda: _frontend_revision(static_dir),
        )
        return ClientStateResponse(
            checked_at=datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            season=board_state["season"] if board_state is not None else None,
            board_revision=board_state["board_revision"] if board_state is not None else None,
            backend_loaded_revision=backend_loaded_revision,
            backend_source_revision=backend_source_revision,
            frontend_revision=frontend_revision,
            restart_required=backend_loaded_revision != backend_source_revision,
        )

    @app.get("/stream-health", response_model=StreamHealthResponse, tags=["stream"])
    def stream_health(watch_service: WatchServiceDep) -> StreamHealthResponse:
        summary = watch_service.get_stream_health()
        return StreamHealthResponse(
            checked_at=summary.checked_at,
            status=summary.status,
            active_watch_count=summary.active_watch_count,
            healthy_watch_count=summary.healthy_watch_count,
            overdue_watch_count=summary.overdue_watch_count,
            error_watch_count=summary.error_watch_count,
            pending_watch_count=summary.pending_watch_count,
            problem_watches=[
                StreamHealthIssueResponse(
                    watch_id=issue.watch_id,
                    label=issue.label,
                    url=issue.url,
                    health_status=issue.health_status,
                    poll_interval_minutes=issue.poll_interval_minutes,
                    last_checked_at=issue.last_checked_at,
                    last_status_code=issue.last_status_code,
                    last_error=issue.last_error,
                )
                for issue in summary.problem_watches
            ],
        )

    @app.get("/live-updates", include_in_schema=False)
    async def live_updates(
        request: Request,
        store: StoreDep,
        watch_service: WatchServiceDep,
        season: int | None = Query(default=None, ge=2000, le=2100),
    ) -> StreamingResponse:
        async def event_stream():
            last_revision: str | None = None
            idle_ticks = 0
            while True:
                if await request.is_disconnected():
                    break

                snapshot = _live_update_state(store, watch_service, season)
                revision = str(snapshot["revision"])
                if revision != last_revision:
                    last_revision = revision
                    idle_ticks = 0
                    yield (
                        "event: live-update\n"
                        f"data: {json.dumps(snapshot, separators=(',', ':'))}\n\n"
                    )
                else:
                    idle_ticks += 1
                    if idle_ticks >= 15:
                        idle_ticks = 0
                        yield ": keep-alive\n\n"

                await asyncio.sleep(1)

        return StreamingResponse(
            event_stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    @app.post(
        "/stream/refresh",
        response_model=StreamRefreshResponse,
        tags=["stream"],
        responses={409: {"description": "A refresh is already running."}},
    )
    def refresh_stream(
        payload: StreamRefreshRequest,
        request: Request,
        store: StoreDep,
        watch_service: WatchServiceDep,
        tournament_service: TournamentIngestionServiceDep,
    ) -> StreamRefreshResponse:
        refresh_lock = request.app.state.refresh_lock
        if not refresh_lock.acquire(blocking=False):
            raise HTTPException(
                status_code=409,
                detail="A data refresh is already in progress.",
            )

        try:
            if payload.force_all_watches:
                watch_results = watch_service.run_active_watches()
            else:
                watch_results = watch_service.run_due_watches(limit=1000)

            touched_seasons = set()
            for result in watch_results:
                if result.snapshot is None:
                    continue
                snapshot_row = store.get_document_snapshot(result.snapshot.id)
                if snapshot_row is None or snapshot_row["season"] is None:
                    continue
                touched_seasons.add(int(snapshot_row["season"]))

            tournament_sync = None
            if payload.include_tournament_sync:
                sync_target = None
                if payload.season is not None:
                    sync_target = (
                        payload.season,
                        payload.ncaa_season_year or payload.season - 1,
                    )
                else:
                    tournaments = store.list_tournaments()
                    if tournaments:
                        latest = tournaments[0]
                        sync_target = (
                            int(latest["season"]),
                            int(latest["ncaa_season_year"] or (int(latest["season"]) - 1)),
                        )
                if sync_target is not None:
                    tournament_result = tournament_service.sync_tournament(
                        season=sync_target[0],
                        ncaa_season_year=sync_target[1],
                    )
                    touched_seasons.add(int(tournament_result.season))
                    tournament_sync = TournamentRefreshSummaryResponse(
                        season=tournament_result.season,
                        ncaa_season_year=tournament_result.ncaa_season_year,
                        tournament_id=tournament_result.tournament_id,
                        bracket_summary=tournament_result.bracket_summary,
                        team_stats_summary=tournament_result.team_stats_summary,
                    )

            for season in sorted(touched_seasons):
                TeamContextService(store).refresh_for_season(season)

            checkpoint = None
            if payload.create_checkpoint:
                checkpoint_label = payload.checkpoint_label or (
                    "Frontend refresh "
                    + datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
                )
                checkpoint_id = store.create_data_checkpoint(label=checkpoint_label)
                checkpoint_row = store.get_data_checkpoint(checkpoint_id)
                if checkpoint_row is not None:
                    checkpoint = DataCheckpointResponse(**dict(checkpoint_row))

            health_summary = watch_service.get_stream_health()
            stream_health_response = StreamHealthResponse(
                checked_at=health_summary.checked_at,
                status=health_summary.status,
                active_watch_count=health_summary.active_watch_count,
                healthy_watch_count=health_summary.healthy_watch_count,
                overdue_watch_count=health_summary.overdue_watch_count,
                error_watch_count=health_summary.error_watch_count,
                pending_watch_count=health_summary.pending_watch_count,
                problem_watches=[
                    StreamHealthIssueResponse(
                        watch_id=issue.watch_id,
                        label=issue.label,
                        url=issue.url,
                        health_status=issue.health_status,
                        poll_interval_minutes=issue.poll_interval_minutes,
                        last_checked_at=issue.last_checked_at,
                        last_status_code=issue.last_status_code,
                        last_error=issue.last_error,
                    )
                    for issue in health_summary.problem_watches
                ],
            )
            return StreamRefreshResponse(
                status="ok",
                refreshed_watch_count=len(watch_results),
                watch_results=[
                    SourceWatchRunResponse(
                        **dict(store.list_source_watch_runs(watch_id=result.watch_id, limit=1)[0])
                    )
                    for result in watch_results
                ],
                tournament_sync=tournament_sync,
                checkpoint=checkpoint,
                stream_health=stream_health_response,
            )
        finally:
            refresh_lock.release()

    @app.get("/dashboard", response_class=HTMLResponse, tags=["dashboard"])
    def dashboard() -> FileResponse:
        target = dashboard_app_dir / "_shell.html"
        if target.exists():
            return FileResponse(target)
        return FileResponse(static_dir / "dashboard.html")

    @app.get("/dashboard/{asset_path:path}", include_in_schema=False)
    def dashboard_assets(asset_path: str) -> FileResponse:
        target = dashboard_app_dir / asset_path
        if target.is_file():
            return FileResponse(target)

        shell_target = dashboard_app_dir / "_shell.html"
        if shell_target.exists():
            return FileResponse(shell_target)

        raise HTTPException(status_code=404, detail="Dashboard asset not found.")

    @app.get("/sources", response_model=list[SourceResponse], tags=["sources"])
    def list_sources(store: StoreDep) -> list[SourceResponse]:
        return [
            SourceResponse(
                id=int(row["id"]),
                slug=str(row["slug"]),
                authority_level=str(row["authority_level"]),
                name=str(row["name"]),
                base_url=row["base_url"],
                allowed_hosts=json.loads(row["allowed_hosts_json"]),
                notes=row["notes"],
            )
            for row in store.list_sources()
        ]

    @app.get("/watches", response_model=list[SourceWatchResponse], tags=["watches"])
    def list_watches(
        store: StoreDep,
        active_only: bool = Query(default=False),
        limit: int = Query(default=200, ge=1, le=1000),
    ) -> list[SourceWatchResponse]:
        return [
            SourceWatchResponse(**dict(row))
            for row in store.list_source_watches(active_only=active_only, limit=limit)
        ]

    @app.post("/watches", response_model=SourceWatchResponse, tags=["watches"])
    def create_watch(
        payload: SourceWatchCreateRequest,
        store: StoreDep,
    ) -> SourceWatchResponse:
        watch_id = store.create_source_watch(**payload.model_dump())
        row = store.get_source_watch(watch_id)
        if row is None:
            raise HTTPException(
                status_code=500,
                detail="Watch was created but could not be reloaded.",
            )
        return SourceWatchResponse(**dict(row))

    @app.get("/watch-runs", response_model=list[SourceWatchRunResponse], tags=["watches"])
    def list_watch_runs(
        store: StoreDep,
        watch_id: int | None = Query(default=None),
        limit: int = Query(default=100, ge=1, le=1000),
    ) -> list[SourceWatchRunResponse]:
        return [
            SourceWatchRunResponse(**dict(row))
            for row in store.list_source_watch_runs(watch_id=watch_id, limit=limit)
        ]

    @app.post("/watches/run-due", response_model=list[SourceWatchRunResponse], tags=["watches"])
    def run_due_watches(
        payload: SourceWatchRunRequest,
        watch_service: WatchServiceDep,
        store: StoreDep,
    ) -> list[SourceWatchRunResponse]:
        watch_service.run_due_watches(limit=payload.limit)
        return [
            SourceWatchRunResponse(**dict(row))
            for row in store.list_source_watch_runs(limit=payload.limit)
        ]

    @app.post(
        "/watches/{watch_id}/run",
        response_model=SourceWatchRunResponse,
        tags=["watches"],
    )
    def run_watch(
        watch_id: int,
        watch_service: WatchServiceDep,
        store: StoreDep,
    ) -> SourceWatchRunResponse:
        watch_service.run_watch(watch_id)
        row = store.list_source_watch_runs(watch_id=watch_id, limit=1)[0]
        return SourceWatchRunResponse(**dict(row))

    @app.post(
        "/watches/seed-team-seasons",
        response_model=list[SourceWatchResponse],
        tags=["watches"],
    )
    def seed_team_season_watches(
        payload: SourceWatchSeedRequest,
        watch_service: WatchServiceDep,
        store: StoreDep,
    ) -> list[SourceWatchResponse]:
        watch_ids = watch_service.seed_team_season_watches(
            season=payload.season,
            poll_interval_minutes=payload.poll_interval_minutes,
        )
        rows = [store.get_source_watch(watch_id) for watch_id in watch_ids]
        return [SourceWatchResponse(**dict(row)) for row in rows if row is not None]

    @app.post(
        "/watches/seed-year-round",
        response_model=list[SourceWatchResponse],
        tags=["watches"],
    )
    def seed_year_round_watches(
        watch_service: WatchServiceDep,
        store: StoreDep,
    ) -> list[SourceWatchResponse]:
        watch_ids = watch_service.seed_year_round_watches()
        rows = [store.get_source_watch(watch_id) for watch_id in watch_ids]
        return [SourceWatchResponse(**dict(row)) for row in rows if row is not None]

    @app.get("/checkpoints", response_model=list[DataCheckpointResponse], tags=["stream"])
    def list_checkpoints(
        store: StoreDep,
        limit: int = Query(default=100, ge=1, le=500),
    ) -> list[DataCheckpointResponse]:
        return [DataCheckpointResponse(**dict(row)) for row in store.list_data_checkpoints(limit)]

    @app.post("/checkpoints", response_model=DataCheckpointResponse, tags=["stream"])
    def create_checkpoint(
        payload: DataCheckpointCreateRequest,
        store: StoreDep,
    ) -> DataCheckpointResponse:
        checkpoint_id = store.create_data_checkpoint(**payload.model_dump())
        row = store.get_data_checkpoint(checkpoint_id)
        if row is None:
            raise HTTPException(
                status_code=500,
                detail="Checkpoint was created but could not be reloaded.",
            )
        return DataCheckpointResponse(**dict(row))

    @app.get(
        "/checkpoints/{checkpoint_id}",
        response_model=DataCheckpointDetailResponse,
        tags=["stream"],
    )
    def get_checkpoint(
        checkpoint_id: int,
        store: StoreDep,
    ) -> DataCheckpointDetailResponse:
        checkpoint = store.get_data_checkpoint(checkpoint_id)
        if checkpoint is None:
            raise HTTPException(
                status_code=404,
                detail=f"No checkpoint found for id {checkpoint_id}.",
            )
        entries = [
            DataCheckpointEntryResponse(**dict(row))
            for row in store.list_data_checkpoint_entries(checkpoint_id)
        ]
        return DataCheckpointDetailResponse(
            checkpoint=DataCheckpointResponse(**dict(checkpoint)),
            entries=entries,
        )

    @app.get("/snapshots", response_model=list[SnapshotResponse], tags=["snapshots"])
    def list_snapshots(
        store: StoreDep,
        limit: int = Query(default=50, ge=1, le=500),
        source_slug: str | None = Query(default=None),
    ) -> list[SnapshotResponse]:
        return [
            SnapshotResponse(**dict(row))
            for row in store.list_document_snapshots(limit=limit, source_slug=source_slug)
        ]

    @app.post("/snapshots/fetch", response_model=FetchSnapshotResponse, tags=["snapshots"])
    def fetch_snapshot(
        payload: FetchSnapshotRequest,
        service: SnapshotServiceDep,
    ) -> FetchSnapshotResponse:
        result = service.fetch_and_store_snapshot(**payload.model_dump())
        return FetchSnapshotResponse(
            snapshot=SnapshotResponse(
                id=result.snapshot.id,
                source_slug=result.snapshot.source_slug,
                url=result.snapshot.url,
                checksum_sha256=result.snapshot.checksum_sha256,
                storage_path=result.snapshot.storage_path,
                fetched_at=result.snapshot.fetched_at,
            ),
            parsed_summary=ParsedSummaryResponse(**result.parsed_summary),
        )

    @app.get("/teams", response_model=list[TeamResponse], tags=["teams"])
    def list_teams(
        store: StoreDep,
        limit: int = Query(default=100, ge=1, le=500),
    ) -> list[TeamResponse]:
        return [TeamResponse(**dict(row)) for row in store.list_teams(limit=limit)]

    @app.post("/teams", response_model=TeamResponse, tags=["teams"])
    def create_team(
        payload: TeamCreateRequest,
        store: StoreDep,
    ) -> TeamResponse:
        team_id = store.upsert_team(**payload.model_dump())
        row = next(
            row for row in store.list_teams(limit=500) if int(row["id"]) == team_id
        )
        return TeamResponse(**dict(row))

    @app.get("/bracket", response_model=TournamentBracketResponse, tags=["bracket"])
    def get_bracket(
        store: StoreDep,
        simulations: int | None = Query(default=None, ge=100, le=50000),
        season: int | None = Query(default=None, ge=2000, le=2100),
    ) -> TournamentBracketResponse:
        tournament = TournamentService(
            simulations=simulations,
            store=store,
            season=season,
        ).build_bracket(persist_predictions=False)
        return TournamentBracketResponse(**tournament)

    @app.post("/bracket/run", response_model=TournamentBracketResponse, tags=["bracket"])
    def run_bracket(
        store: StoreDep,
        simulations: int | None = Query(default=None, ge=100, le=50000),
        season: int | None = Query(default=None, ge=2000, le=2100),
    ) -> TournamentBracketResponse:
        tournament = TournamentService(
            simulations=simulations,
            store=store,
            season=season,
        ).build_bracket(persist_predictions=True)
        return TournamentBracketResponse(**tournament)

    @app.get("/bracket/evaluation", response_model=BracketEvaluationResponse, tags=["bracket"])
    def get_bracket_evaluation(
        store: StoreDep,
        simulations: int | None = Query(default=None, ge=100, le=50000),
        season: int | None = Query(default=None, ge=2000, le=2100),
    ) -> BracketEvaluationResponse:
        evaluation = TournamentService(
            simulations=simulations,
            store=store,
            season=season,
        ).evaluate_bracket()
        if evaluation is None:
            raise HTTPException(
                status_code=404,
                detail="No tournament data found to evaluate bracket accuracy.",
            )
        return BracketEvaluationResponse(**evaluation)

    @app.get("/model-activity", response_model=ModelActivityResponse, tags=["bracket"])
    def get_model_activity(
        store: StoreDep,
        season: int | None = Query(default=None, ge=2000, le=2100),
        limit: int = Query(default=6, ge=1, le=20),
    ) -> ModelActivityResponse:
        resolved_season = season
        if resolved_season is None:
            tournaments = store.list_tournaments()
            if not tournaments:
                raise HTTPException(
                    status_code=404,
                    detail="No tournament data found to inspect model activity.",
                )
            resolved_season = int(tournaments[0]["season"])

        activity_row = store.summarize_bracket_prediction_activity(resolved_season)
        recent_runs = [
            ModelActivityRunResponse(**dict(row))
            for row in store.list_bracket_prediction_runs(resolved_season, limit=limit)
        ]
        current_prediction_count = store.count_latest_pregame_predictions(resolved_season)
        latest_monitor_row = next(
            iter(
                store.list_latest_derived_feature_snapshots(
                    resolved_season,
                    "tournament_model_monitor",
                    entity_type="game",
                )
            ),
            None,
        )

        latest_monitor = None
        if latest_monitor_row is not None:
            values = json.loads(str(latest_monitor_row["values_json"]))
            simulation_settings = values.get("simulation_settings")
            latest_monitor = ModelActivityMonitorResponse(
                captured_at=str(latest_monitor_row["as_of_date"]),
                model_version=(
                    str(values["model_version"])
                    if values.get("model_version") is not None
                    else None
                ),
                evaluated_games=int(values.get("evaluated_games", 0)),
                correct_picks=int(values.get("correct_picks", 0)),
                pick_accuracy=float(values.get("pick_accuracy", 0.0)),
                average_brier=float(values.get("average_brier", 0.0)),
                average_log_loss=float(values.get("average_log_loss", 0.0)),
                meets_target=bool(values.get("meets_target", False)),
                calibration_ready=bool(values.get("calibration_ready", False)),
                tuning_sample_size=int(values.get("tuning_sample_size", 0)),
                lineup_feature_coverage_pct=float(
                    values.get("lineup_feature_coverage_pct", 0.0)
                ),
                simulation_settings=(
                    SimulationSettingsResponse(**simulation_settings)
                    if isinstance(simulation_settings, dict)
                    else None
                ),
            )

        return ModelActivityResponse(
            season=resolved_season,
            run_count=int(activity_row["run_count"]) if activity_row is not None else 0,
            stored_matchup_count=(
                int(activity_row["stored_matchup_count"])
                if activity_row is not None
                else 0
            ),
            current_prediction_count=current_prediction_count,
            evaluated_prediction_count=(
                int(activity_row["evaluated_prediction_count"])
                if activity_row is not None
                else 0
            ),
            latest_run_at=(
                str(activity_row["latest_run_at"])
                if activity_row is not None and activity_row["latest_run_at"] is not None
                else None
            ),
            recent_runs=recent_runs,
            latest_monitor=latest_monitor,
        )

    @app.get(
        "/source-coverage/readiness",
        response_model=SourceCoverageReadinessResponse,
        tags=["sources"],
    )
    def get_source_coverage_readiness(
        store: StoreDep,
        season: int | None = Query(default=None, ge=2000, le=2100),
    ) -> SourceCoverageReadinessResponse:
        resolved_season = season
        if resolved_season is None:
            known_seasons = {
                int(row["season"])
                for row in store.list_team_seasons(limit=1000)
            }
            known_seasons.update(int(row["season"]) for row in store.list_tournaments())
            if not known_seasons:
                raise HTTPException(
                    status_code=404,
                    detail="No season data found to inspect source coverage readiness.",
                )
            resolved_season = max(known_seasons)

        summary = SourceCoverageReadinessService(store).summarize(resolved_season)
        return SourceCoverageReadinessResponse(
            season=summary.season,
            total_teams=summary.total_teams,
            registered_sources=summary.registered_sources,
            missing_sources=summary.missing_sources,
            configured_watch_count=summary.configured_watch_count,
            required_watch_count=summary.required_watch_count,
            missing_watch_labels=summary.missing_watch_labels,
            teams_with_team_stats=summary.teams_with_team_stats,
            teams_with_lineup_context=summary.teams_with_lineup_context,
            ready=summary.ready,
            missing_teams=[
                SourceCoverageTeamReadinessResponse(
                    team_id=row.team_id,
                    display_name=row.display_name,
                    team_stats_present=row.team_stats_present,
                    lineup_context_present=row.lineup_context_present,
                )
                for row in summary.missing_teams
            ],
        )

    @app.get(
        "/school-context/readiness",
        response_model=SourceCoverageReadinessResponse,
        include_in_schema=False,
    )
    def get_school_context_readiness_alias(
        store: StoreDep,
        season: int | None = Query(default=None, ge=2000, le=2100),
    ) -> SourceCoverageReadinessResponse:
        return get_source_coverage_readiness(store=store, season=season)

    @app.get("/tournaments", response_model=list[TournamentSummaryResponse], tags=["tournaments"])
    def list_tournaments(store: StoreDep) -> list[TournamentSummaryResponse]:
        return [TournamentSummaryResponse(**dict(row)) for row in store.list_tournaments()]

    @app.get(
        "/tournaments/{season}",
        response_model=TournamentSummaryResponse,
        tags=["tournaments"],
    )
    def get_tournament_summary(season: int, store: StoreDep) -> TournamentSummaryResponse:
        row = store.get_tournament(season)
        if row is None:
            raise HTTPException(
                status_code=404,
                detail=f"No tournament data found for season {season}.",
            )
        return TournamentSummaryResponse(**dict(row))

    @app.post(
        "/tournaments/sync",
        response_model=TournamentSyncResponse,
        tags=["tournaments"],
    )
    def sync_tournament(
        payload: TournamentSyncRequest,
        service: TournamentIngestionServiceDep,
    ) -> TournamentSyncResponse:
        result = service.sync_tournament(**payload.model_dump())
        return TournamentSyncResponse(
            season=result.season,
            ncaa_season_year=result.ncaa_season_year,
            tournament_id=result.tournament_id,
            bracket_snapshot=SnapshotResponse(
                id=result.bracket_snapshot.id,
                source_slug=result.bracket_snapshot.source_slug,
                url=result.bracket_snapshot.url,
                checksum_sha256=result.bracket_snapshot.checksum_sha256,
                storage_path=result.bracket_snapshot.storage_path,
                fetched_at=result.bracket_snapshot.fetched_at,
            ),
            team_stats_snapshot=SnapshotResponse(
                id=result.team_stats_snapshot.id,
                source_slug=result.team_stats_snapshot.source_slug,
                url=result.team_stats_snapshot.url,
                checksum_sha256=result.team_stats_snapshot.checksum_sha256,
                storage_path=result.team_stats_snapshot.storage_path,
                fetched_at=result.team_stats_snapshot.fetched_at,
            ),
            bracket_summary=result.bracket_summary,
            team_stats_summary=result.team_stats_summary,
        )

    @app.get(
        "/tournaments/{season}/games",
        response_model=list[TournamentGameResponse],
        tags=["tournaments"],
    )
    def list_tournament_games(season: int, store: StoreDep) -> list[TournamentGameResponse]:
        team_rows = store.list_tournament_game_teams(season)
        teams_by_game: dict[int, list[TournamentGameTeamResponse]] = {}
        for row in team_rows:
            teams_by_game.setdefault(int(row["tournament_game_id"]), []).append(
                TournamentGameTeamResponse(**dict(row))
            )

        return [
            TournamentGameResponse(**dict(row), teams=teams_by_game.get(int(row["id"]), []))
            for row in store.list_tournament_games(season)
        ]

    @app.get(
        "/tournaments/{season}/team-stats",
        response_model=list[TeamStatSnapshotResponse],
        tags=["tournaments"],
    )
    def list_tournament_team_stats(
        season: int,
        store: StoreDep,
        limit: int = Query(default=200, ge=1, le=500),
    ) -> list[TeamStatSnapshotResponse]:
        return [
            TeamStatSnapshotResponse(**dict(row))
            for row in store.list_team_stat_snapshots(season=season, limit=limit)
        ]

    return app


app = create_app()

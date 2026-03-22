from __future__ import annotations

import argparse
import json
from pathlib import Path

from .http_client import OfficialHTTPClient
from .services import NCAATournamentIngestionService, SourceCoverageReadinessService
from .settings import AppSettings
from .store import OfficialCBBStore
from .watching import SourceWatchService


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="official-cbb",
        description="NCAA plus ESPN CBB data store.",
    )
    parser.add_argument("--db", default=str(Path("data") / "official_cbb.sqlite3"))
    parser.add_argument("--snapshots-dir", default=None)
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("init-db")
    subparsers.add_parser("seed-sources")
    subparsers.add_parser("list-sources")
    subparsers.add_parser("list-tournaments")
    subparsers.add_parser("list-watches")
    subparsers.add_parser("list-watch-runs")
    subparsers.add_parser("stream-health")
    subparsers.add_parser("seed-year-round-watches")
    subparsers.add_parser("list-checkpoints")
    readiness = subparsers.add_parser("source-coverage-readiness")
    readiness.add_argument("--season", type=int)
    legacy_readiness = subparsers.add_parser(
        "school-context-readiness",
        help=argparse.SUPPRESS,
    )
    legacy_readiness.add_argument("--season", type=int)

    create_checkpoint = subparsers.add_parser("create-checkpoint")
    create_checkpoint.add_argument("--label", required=True)
    create_checkpoint.add_argument("--note")

    register = subparsers.add_parser("register-source")
    register.add_argument("--slug", required=True)
    register.add_argument(
        "--authority",
        required=True,
        choices=["ncaa", "school", "conference", "media"],
    )
    register.add_argument("--name", required=True)
    register.add_argument("--base-url")
    register.add_argument("--allowed-host", action="append", dest="allowed_hosts", required=True)
    register.add_argument("--notes")

    fetch = subparsers.add_parser("fetch-snapshot")
    fetch.add_argument("--source", required=True)
    fetch.add_argument("--url", required=True)
    fetch.add_argument("--title")
    fetch.add_argument("--season", type=int)
    fetch.add_argument("--team-id", type=int)
    fetch.add_argument("--conference-code")
    fetch.add_argument("--parser-hint")
    fetch.add_argument("--published-at")

    ingest = subparsers.add_parser("ingest-file")
    ingest.add_argument("--source", required=True)
    ingest.add_argument("--path", required=True)
    ingest.add_argument("--url", required=True)
    ingest.add_argument("--title")
    ingest.add_argument("--season", type=int)
    ingest.add_argument("--team-id", type=int)
    ingest.add_argument("--conference-code")
    ingest.add_argument("--parser-hint")
    ingest.add_argument("--published-at")

    sync_tournament = subparsers.add_parser("sync-ncaa-tournament")
    sync_tournament.add_argument("--season", type=int, required=True)
    sync_tournament.add_argument("--ncaa-season-year", type=int)

    list_games = subparsers.add_parser("list-tournament-games")
    list_games.add_argument("--season", type=int, required=True)

    add_watch = subparsers.add_parser("add-watch")
    add_watch.add_argument("--source", required=True)
    add_watch.add_argument("--url", required=True)
    add_watch.add_argument("--label", required=True)
    add_watch.add_argument("--watch-type", default="document")
    add_watch.add_argument("--parser-hint")
    add_watch.add_argument("--team-id", type=int)
    add_watch.add_argument("--season", type=int)
    add_watch.add_argument("--conference-code")
    add_watch.add_argument("--poll-interval-minutes", type=int, default=60)

    run_watch = subparsers.add_parser("run-watch")
    run_watch.add_argument("--watch-id", type=int, required=True)

    run_due = subparsers.add_parser("run-due-watches")
    run_due.add_argument("--limit", type=int, default=10)

    seed_watchers = subparsers.add_parser("seed-team-season-watches")
    seed_watchers.add_argument("--season", type=int, required=True)
    seed_watchers.add_argument("--poll-interval-minutes", type=int, default=240)
    return parser


def main() -> None:
    args = build_parser().parse_args()
    store = OfficialCBBStore(args.db, args.snapshots_dir)

    if args.command == "init-db":
        store.initialize()
        print(f"Initialized database at {Path(args.db).resolve()}")
        return

    if args.command == "seed-sources":
        store.initialize()
        store.seed_default_sources()
        print("Seeded default official sources.")
        return

    if args.command == "list-sources":
        store.initialize()
        for row in store.list_sources():
            hosts = ", ".join(json.loads(row["allowed_hosts_json"]))
            print(f"{row['slug']} [{row['authority_level']}] {row['name']} | hosts: {hosts}")
        return

    if args.command == "list-tournaments":
        store.initialize()
        for row in store.list_tournaments():
            print(
                f"{row['season']} {row['title']} | games={row['game_count']} "
                f"team-stats={row['team_stat_count']}"
            )
        return

    if args.command == "list-watches":
        store.initialize()
        for row in store.list_source_watches():
            print(
                f"{row['id']} | {row['source_slug']} | {row['watch_type']} | "
                f"{row['label']} | every {row['poll_interval_minutes']} min"
            )
        return

    if args.command == "list-watch-runs":
        store.initialize()
        for row in store.list_source_watch_runs():
            print(
                f"{row['id']} | watch={row['watch_id']} | {row['outcome']} | "
                f"{row['started_at']}"
            )
        return

    if args.command == "list-checkpoints":
        store.initialize()
        for row in store.list_data_checkpoints():
            print(
                f"{row['id']} | {row['label']} | captured={row['captured_watch_count']} "
                f"| {row['created_at']}"
            )
        return

    if args.command in {"source-coverage-readiness", "school-context-readiness"}:
        store.initialize()
        season = args.season
        if season is None:
            known_seasons = {
                int(row["season"])
                for row in store.list_team_seasons(limit=1000)
            }
            known_seasons.update(int(row["season"]) for row in store.list_tournaments())
            if not known_seasons:
                print("No season data found.")
                return
            season = max(known_seasons)
        summary = SourceCoverageReadinessService(store).summarize(season)
        print(
            f"season={summary.season} ready={summary.ready} "
            f"sources={','.join(summary.registered_sources)} "
            f"missing_sources={','.join(summary.missing_sources) or '-'} "
            f"watches={summary.configured_watch_count}/{summary.required_watch_count} "
            f"missing_watches={','.join(summary.missing_watch_labels) or '-'} "
            f"teams={summary.total_teams} team_stats={summary.teams_with_team_stats} "
            f"lineup_context={summary.teams_with_lineup_context}"
        )
        for row in summary.missing_teams[:25]:
            print(
                f"{row.display_name} | team_stats={row.team_stats_present} "
                f"lineup_context={row.lineup_context_present}"
            )
        return

    if args.command == "create-checkpoint":
        store.initialize()
        checkpoint_id = store.create_data_checkpoint(
            label=args.label,
            note=args.note,
        )
        print(f"Created checkpoint {checkpoint_id}")
        return

    if args.command == "register-source":
        store.initialize()
        source_id = store.register_source(
            slug=args.slug,
            authority_level=args.authority,
            name=args.name,
            base_url=args.base_url,
            allowed_hosts=args.allowed_hosts,
            notes=args.notes,
        )
        print(f"Registered source {args.slug} with id {source_id}")
        return

    if args.command == "fetch-snapshot":
        store.initialize()
        snapshot = store.fetch_snapshot(
            source_slug=args.source,
            url=args.url,
            title=args.title,
            season=args.season,
            team_id=args.team_id,
            conference_code=args.conference_code,
            parser_hint=args.parser_hint,
            published_at=args.published_at,
        )
        print(f"Stored snapshot {snapshot.id} at {snapshot.storage_path}")
        return

    if args.command == "ingest-file":
        store.initialize()
        snapshot = store.ingest_file_snapshot(
            source_slug=args.source,
            path=args.path,
            url=args.url,
            title=args.title,
            season=args.season,
            team_id=args.team_id,
            conference_code=args.conference_code,
            parser_hint=args.parser_hint,
            published_at=args.published_at,
        )
        print(f"Stored snapshot {snapshot.id} at {snapshot.storage_path}")
        return

    if args.command == "sync-ncaa-tournament":
        store.initialize()
        settings = AppSettings(
            db_path=args.db,
            snapshots_dir=args.snapshots_dir or "data/snapshots",
        )
        http_client = OfficialHTTPClient(settings)
        try:
            service = NCAATournamentIngestionService(store=store, http_client=http_client)
            result = service.sync_tournament(
                season=args.season,
                ncaa_season_year=args.ncaa_season_year,
            )
        finally:
            http_client.close()
        print(
            f"Synced season {result.season} tournament data | "
            f"games={result.bracket_summary['contest_count']} "
            f"team-stats={result.team_stats_summary['team_count']}"
        )
        return

    if args.command == "list-tournament-games":
        store.initialize()
        for row in store.list_tournament_games(args.season):
            print(
                f"{row['round_number']} | {row['bracket_id']} | "
                f"{row['region_title'] or row['region_position'] or 'N/A'} | "
                f"{row['status_code_display'] or row['game_state'] or 'unknown'}"
            )
        return

    if args.command == "add-watch":
        store.initialize()
        watch_id = store.create_source_watch(
            source_slug=args.source,
            url=args.url,
            label=args.label,
            watch_type=args.watch_type,
            parser_hint=args.parser_hint,
            team_id=args.team_id,
            season=args.season,
            conference_code=args.conference_code,
            poll_interval_minutes=args.poll_interval_minutes,
        )
        print(f"Created watch {watch_id}")
        return

    if args.command in {
        "run-watch",
        "run-due-watches",
        "seed-team-season-watches",
        "seed-year-round-watches",
        "stream-health",
    }:
        store.initialize()
        settings = AppSettings(
            db_path=args.db,
            snapshots_dir=args.snapshots_dir or "data/snapshots",
        )
        http_client = OfficialHTTPClient(settings)
        watch_service = SourceWatchService(store=store, http_client=http_client)
        try:
            if args.command == "run-watch":
                result = watch_service.run_watch(args.watch_id)
                print(
                    f"Watch {result.watch_id} | {result.outcome} | "
                    f"{result.snapshot.id if result.snapshot else 'no-snapshot'}"
                )
                return

            if args.command == "run-due-watches":
                results = watch_service.run_due_watches(limit=args.limit)
                print(f"Ran {len(results)} due watches")
                for result in results:
                    print(
                        f"{result.watch_id} | {result.outcome} | "
                        f"{result.snapshot.id if result.snapshot else 'no-snapshot'}"
                    )
                return

            if args.command == "stream-health":
                summary = watch_service.get_stream_health()
                print(
                    f"{summary.status} | active={summary.active_watch_count} "
                    f"healthy={summary.healthy_watch_count} "
                    f"overdue={summary.overdue_watch_count} "
                    f"errors={summary.error_watch_count} "
                    f"pending={summary.pending_watch_count}"
                )
                for issue in summary.problem_watches:
                    print(
                        f"{issue.watch_id} | {issue.health_status} | {issue.label} | "
                        f"{issue.last_checked_at or 'never'}"
                    )
                return

            if args.command == "seed-year-round-watches":
                watch_ids = watch_service.seed_year_round_watches()
                print(f"Created or refreshed {len(watch_ids)} year-round watches")
                return

            watch_ids = watch_service.seed_team_season_watches(
                season=args.season,
                poll_interval_minutes=args.poll_interval_minutes,
            )
            print(f"Created or refreshed {len(watch_ids)} watches from team seasons")
            return
        finally:
            http_client.close()


if __name__ == "__main__":
    try:
        main()
    except ValueError as exc:
        print(f"Error: {exc}")
        raise SystemExit(2) from exc
    except Exception as exc:
        print(f"Error: {exc}")
        raise SystemExit(1) from exc

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from .defaults import DEFAULT_YEAR_ROUND_WATCHES
from .http_client import OfficialHTTPClient
from .services import NCAATournamentIngestionService, TeamContextService
from .store import OfficialCBBStore, SnapshotRecord, utc_now_iso
from .tournament import TournamentService


def _parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    normalized = value.replace("Z", "+00:00")
    if " " in normalized and "T" not in normalized:
        normalized = normalized.replace(" ", "T")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


@dataclass(slots=True)
class SourceWatchRunResult:
    watch_id: int
    outcome: str
    snapshot: SnapshotRecord | None
    status_code: int | None
    error_text: str | None = None


@dataclass(slots=True)
class SourceWatchIssue:
    watch_id: int
    label: str
    url: str
    health_status: str
    poll_interval_minutes: int
    last_checked_at: str | None
    last_status_code: int | None
    last_error: str | None


@dataclass(slots=True)
class StreamHealthSummary:
    checked_at: str
    status: str
    active_watch_count: int
    healthy_watch_count: int
    overdue_watch_count: int
    error_watch_count: int
    pending_watch_count: int
    problem_watches: list[SourceWatchIssue]


class SourceWatchService:
    overdue_multiplier = 2
    tournament_refresh_watch_types = frozenset({"scoreboard", "scoreboard_api"})

    def __init__(self, store: OfficialCBBStore, http_client: OfficialHTTPClient) -> None:
        self.store = store
        self.http_client = http_client

    def run_watch(self, watch_id: int) -> SourceWatchRunResult:
        watch = self.store.get_source_watch(watch_id)
        if watch is None:
            raise ValueError(f"Watch {watch_id} was not found.")
        started_at = utc_now_iso()
        try:
            fetched = self.http_client.fetch(
                watch["url"],
                follow_redirects=False,
            )
            snapshot = self.store.store_snapshot_content(
                source_slug=str(watch["source_slug"]),
                url=fetched.url,
                content=fetched.content,
                content_type=fetched.content_type,
                title=str(watch["label"]),
                season=watch["season"],
                team_id=watch["team_id"],
                conference_code=watch["conference_code"],
                parser_hint=watch["parser_hint"],
            )
            previous_snapshot_id = watch["last_snapshot_id"]
            outcome = "updated" if previous_snapshot_id != snapshot.id else "unchanged"
            if outcome == "updated" and watch["parser_hint"] in {
                "team_roster_html",
                "official_notes_html",
                "ncaa_stats_html",
            }:
                TeamContextService(self.store).process_snapshot(snapshot.id)
            finished_at = utc_now_iso()
            self.store.record_source_watch_run(
                watch_id=watch_id,
                outcome=outcome,
                started_at=started_at,
                finished_at=finished_at,
                status_code=fetched.status_code,
                snapshot_id=snapshot.id,
                checksum_sha256=snapshot.checksum_sha256,
            )
            return SourceWatchRunResult(
                watch_id=watch_id,
                outcome=outcome,
                snapshot=snapshot,
                status_code=fetched.status_code,
            )
        except Exception as exc:
            finished_at = utc_now_iso()
            self.store.record_source_watch_run(
                watch_id=watch_id,
                outcome="error",
                started_at=started_at,
                finished_at=finished_at,
                error_text=str(exc),
            )
            return SourceWatchRunResult(
                watch_id=watch_id,
                outcome="error",
                snapshot=None,
                status_code=None,
                error_text=str(exc),
            )

    def run_due_watches(self, limit: int = 10) -> list[SourceWatchRunResult]:
        due_results: list[SourceWatchRunResult] = []
        now = datetime.now(timezone.utc)
        watches = self.store.list_source_watches(active_only=True, limit=1000)
        for watch in watches:
            if len(due_results) >= limit:
                break
            last_checked_at = _parse_iso(watch["last_checked_at"])
            interval = timedelta(minutes=int(watch["poll_interval_minutes"]))
            if last_checked_at is None or last_checked_at + interval <= now:
                due_results.append(self.run_watch(int(watch["id"])))
        return due_results

    def run_active_watches(self, limit: int = 1000) -> list[SourceWatchRunResult]:
        results: list[SourceWatchRunResult] = []
        watches = self.store.list_source_watches(active_only=True, limit=limit)
        for watch in watches:
            results.append(self.run_watch(int(watch["id"])))
        return results

    def sync_tournaments_for_results(self, results: list[SourceWatchRunResult]) -> list[int]:
        seasons_to_sync: dict[int, int] = {}
        for result in results:
            if result.outcome != "updated" or result.snapshot is None:
                continue
            watch = self.store.get_source_watch(result.watch_id)
            if watch is None:
                continue
            if str(watch["watch_type"]) not in self.tournament_refresh_watch_types:
                continue
            season = watch["season"]
            if season is None:
                tournaments = self.store.list_tournaments()
                if not tournaments:
                    continue
                season = tournaments[0]["season"]
            if season is None:
                continue
            resolved_season = int(season)
            tournament = self.store.get_tournament(resolved_season)
            ncaa_season_year = (
                int(tournament["ncaa_season_year"])
                if tournament is not None and tournament["ncaa_season_year"] is not None
                else resolved_season - 1
            )
            seasons_to_sync[resolved_season] = ncaa_season_year

        if not seasons_to_sync:
            return []

        service = NCAATournamentIngestionService(self.store, self.http_client)
        synced_seasons: list[int] = []
        for season in sorted(seasons_to_sync):
            before_signature = self._official_result_signature(season)
            service.sync_tournament(
                season=season,
                ncaa_season_year=seasons_to_sync[season],
            )
            after_signature = self._official_result_signature(season)
            if after_signature != before_signature and after_signature:
                TournamentService(store=self.store, season=season).build_bracket(
                    persist_predictions=True
                )
            synced_seasons.append(season)
        return synced_seasons

    def _official_result_signature(
        self,
        season: int,
    ) -> tuple[tuple[int, str, int | None, int | None], ...]:
        games = {
            int(row["id"]): dict(row)
            for row in self.store.list_tournament_games(season)
        }
        teams_by_game: dict[int, list[dict[str, object]]] = {}
        for row in self.store.list_tournament_game_teams(season):
            teams_by_game.setdefault(int(row["tournament_game_id"]), []).append(dict(row))

        signature: list[tuple[int, str, int | None, int | None]] = []
        for game_id, game in games.items():
            slots = sorted(
                teams_by_game.get(game_id, []),
                key=lambda row: int(row["slot_number"]),
            )
            if len(slots) < 2:
                continue
            winner_name = next(
                (
                    str(slot["display_name"])
                    for slot in slots
                    if bool(slot.get("is_winner")) and slot.get("display_name")
                ),
                None,
            )
            status = self._normalized_status(game)
            if winner_name is None and status not in {"final", "post", "complete"}:
                continue
            if winner_name is None:
                scored_slots = [slot for slot in slots if slot.get("score") is not None]
                if len(scored_slots) != 2:
                    continue
                left_score = int(scored_slots[0]["score"])
                right_score = int(scored_slots[1]["score"])
                if left_score == right_score:
                    continue
                winner_name = str(
                    max(scored_slots, key=lambda row: int(row["score"]))["display_name"]
                )
            signature.append(
                (
                    game_id,
                    winner_name,
                    int(slots[0]["score"]) if slots[0].get("score") is not None else None,
                    int(slots[1]["score"]) if slots[1].get("score") is not None else None,
                )
            )
        return tuple(sorted(signature))

    def _normalized_status(self, game: dict[str, object]) -> str:
        raw_status = str(
            game.get("status_code_display")
            or game.get("gamestate_display")
            or game.get("game_state")
            or ""
        )
        return "".join(ch for ch in raw_status.strip().lower() if ch.isalnum())

    def get_stream_health(self) -> StreamHealthSummary:
        now = datetime.now(timezone.utc)
        checked_at = now.replace(microsecond=0).isoformat()
        watches = self.store.list_source_watches(active_only=True, limit=1000)
        healthy_count = 0
        overdue_count = 0
        error_count = 0
        pending_count = 0
        problem_watches: list[SourceWatchIssue] = []

        for watch in watches:
            last_checked_at = _parse_iso(watch["last_checked_at"])
            last_error = watch["last_error"]
            last_status_code = watch["last_status_code"]
            poll_interval_minutes = int(watch["poll_interval_minutes"])
            overdue_deadline = timedelta(
                minutes=poll_interval_minutes * self.overdue_multiplier
            )

            if last_error or (
                last_status_code is not None and int(last_status_code) >= 400
            ):
                error_count += 1
                problem_watches.append(
                    SourceWatchIssue(
                        watch_id=int(watch["id"]),
                        label=str(watch["label"]),
                        url=str(watch["url"]),
                        health_status="error",
                        poll_interval_minutes=poll_interval_minutes,
                        last_checked_at=watch["last_checked_at"],
                        last_status_code=(
                            int(last_status_code) if last_status_code is not None else None
                        ),
                        last_error=str(last_error) if last_error else None,
                    )
                )
                continue

            if last_checked_at is None:
                pending_count += 1
                problem_watches.append(
                    SourceWatchIssue(
                        watch_id=int(watch["id"]),
                        label=str(watch["label"]),
                        url=str(watch["url"]),
                        health_status="pending",
                        poll_interval_minutes=poll_interval_minutes,
                        last_checked_at=None,
                        last_status_code=None,
                        last_error=None,
                    )
                )
                continue

            if last_checked_at + overdue_deadline < now:
                overdue_count += 1
                problem_watches.append(
                    SourceWatchIssue(
                        watch_id=int(watch["id"]),
                        label=str(watch["label"]),
                        url=str(watch["url"]),
                        health_status="overdue",
                        poll_interval_minutes=poll_interval_minutes,
                        last_checked_at=watch["last_checked_at"],
                        last_status_code=(
                            int(last_status_code) if last_status_code is not None else None
                        ),
                        last_error=None,
                    )
                )
                continue

            healthy_count += 1

        status = "ok"
        if error_count > 0:
            status = "error"
        elif overdue_count > 0 or pending_count > 0:
            status = "warn"

        return StreamHealthSummary(
            checked_at=checked_at,
            status=status,
            active_watch_count=len(watches),
            healthy_watch_count=healthy_count,
            overdue_watch_count=overdue_count,
            error_watch_count=error_count,
            pending_watch_count=pending_count,
            problem_watches=problem_watches,
        )

    def seed_team_season_watches(
        self,
        season: int,
        poll_interval_minutes: int = 240,
    ) -> list[int]:
        created_watch_ids: list[int] = []
        for row in self.store.list_team_seasons(season=season):
            team_label = row["display_name"]
            if row["roster_url"]:
                source = self.store.get_source_for_url(row["roster_url"])
                if source is not None:
                    created_watch_ids.append(
                        self.store.create_source_watch(
                            source_slug=str(source["slug"]),
                            url=row["roster_url"],
                            label=f"{team_label} roster ({season})",
                            watch_type="roster",
                            team_id=row["team_id"],
                            season=season,
                            parser_hint="team_roster_html",
                            poll_interval_minutes=poll_interval_minutes,
                        )
                    )
            if row["official_notes_url"]:
                source = self.store.get_source_for_url(row["official_notes_url"])
                if source is not None:
                    created_watch_ids.append(
                        self.store.create_source_watch(
                            source_slug=str(source["slug"]),
                            url=row["official_notes_url"],
                            label=f"{team_label} notes ({season})",
                            watch_type="notes",
                            team_id=row["team_id"],
                            season=season,
                            parser_hint="official_notes_html",
                            poll_interval_minutes=poll_interval_minutes,
                        )
                    )
            if row["ncaa_stats_url"]:
                source = self.store.get_source_for_url(row["ncaa_stats_url"])
                if source is not None:
                    created_watch_ids.append(
                        self.store.create_source_watch(
                            source_slug=str(source["slug"]),
                            url=row["ncaa_stats_url"],
                            label=f"{team_label} NCAA stats ({season})",
                            watch_type="ncaa_stats",
                            team_id=row["team_id"],
                            season=season,
                            parser_hint="ncaa_stats_html",
                            poll_interval_minutes=poll_interval_minutes,
                        )
                    )
        return created_watch_ids

    def seed_year_round_watches(self) -> list[int]:
        created_watch_ids: list[int] = []
        for definition in DEFAULT_YEAR_ROUND_WATCHES:
            created_watch_ids.append(self.store.create_source_watch(**definition))
        return created_watch_ids
